import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import * as THREE from './dist/3d/vendor/three.module.js';
import { batchStaticFurniture } from './dist/3d/static-furniture.js';

const source = fs.readFileSync(new URL('./dist/3d/office3d.js', import.meta.url), 'utf8');
const context = { THREE, DESK_W: 1.7, DESK_D: .85, DESK_H: .75,
  mat: (color, roughness, metalness) => new THREE.MeshStandardMaterial({color, roughness, metalness}),
  document: { createElement: () => ({width: 0, height: 0}) } };
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('function makeDesk()'), source.indexOf('function drawScreen(')), context);

for (const chief of [false, true]) for (const yaw of [0, Math.PI / 2, Math.PI]) {
  const scene = new THREE.Scene(), g = new THREE.Group();
  g.position.set(4, 0, -3); g.rotation.y = yaw; scene.add(g);
  const desk = context.makeDesk(); g.add(desk);
  context.g = g; context.chief = chief; context.desk = desk;
  // Exercise the actual chief/single monitor setup instead of reproducing the angles.
  const setupStart = source.indexOf('      const workObjects=[desk];');
  const setupEnd = source.indexOf('      g.add(monitor.group);', setupStart) + '      g.add(monitor.group);'.length;
  vm.runInContext(`{ ${source.slice(setupStart, setupEnd)}; globalThis.furniture = workObjects; }`, context);
  scene.updateMatrixWorld(true);
  const seat = g.localToWorld(new THREE.Vector3(0, .6, -.72));
  const screens = [];
  g.traverse(o => { if (o.name === 'employee-facing-screen') screens.push(o); });
  assert.equal(screens.length, chief ? 2 : 1);
  for (const screen of screens) {
    const toSeat = seat.clone().sub(screen.getWorldPosition(new THREE.Vector3())); toSeat.y = 0; toSeat.normalize();
    const normal = new THREE.Vector3(0, 0, 1).transformDirection(screen.matrixWorld);
    assert.ok(normal.dot(toSeat) > .95, `screen must face its employee: chief=${chief}, yaw=${yaw}`);
  }
  const keyboard = desk.getObjectByName('keyboard-body');
  const spacebar = desk.getObjectByName('keyboard-spacebar');
  assert.ok(keyboard.position.z < 0, 'keyboard must be between employee and display');
  assert.ok(spacebar.position.z < keyboard.position.z, 'spacebar must occupy the nearest row');
  assert.ok(desk.getObjectByName('mouse').position.x < 0, 'mouse must be on employee right when facing +Z');
  if (chief) assert.equal(screens[0].material, screens[1].material, 'both chief screens show the same live state');
  const before = screens.map(s => s.getWorldPosition(new THREE.Vector3()));
  batchStaticFurniture(scene, context.furniture);
  scene.updateMatrixWorld(true);
  screens.forEach((s, i) => {
    assert.ok(s.parent && s.material.map, 'live screen must survive static furniture batching');
    assert.ok(s.getWorldPosition(new THREE.Vector3()).distanceTo(before[i]) < 1e-9);
  });
}
console.log('PASS: single/dual screens face employee under 3 world rotations; keyboard/spacebar/mouse placement; shared live screen state; static batching retains live screens.');
