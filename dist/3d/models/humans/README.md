# Business human character assets

Source: Microsoft Rocketbox, original Microsoft repository.
https://github.com/microsoft/Microsoft-Rocketbox

Pinned source commit: `0943055db6ec570bcef9f2c8b41c9e5467c808f9`.
License: MIT, Copyright (c) 2020 Microsoft. Retain `LICENSE-Microsoft-Rocketbox.txt` in distributions. Source URLs and SHA-256 hashes are recorded in `SOURCE.json`.

Selected assets: `Business_Male_01` and `Business_Female_01`. Original FBX files are unchanged. Body/head color and opacity textures were converted from TGA to PNG, resized to a maximum of 1024 pixels with alpha retained. Normal/specular maps and facial-blendshape FBXs are intentionally not included.

Integration notes:

- The selected exported FBXs each contain one highest-detail skinned mesh with body, head and opacity material groups. Other LODs exist in the original source collection but are not imported here.
- Both selected assets use `Bip01` skeleton naming. Limb bones include `Bip01 L Thigh`, `Bip01 L Calf`, `Bip01 L Foot`, `Bip01 L Toe0`, `Bip01 L UpperArm`, `Bip01 L Forearm`, `Bip01 L Hand` and right equivalents. Loader name sanitization may remove spaces.
- Source hierarchy has thighs under Spine and clavicles under Neck. Preserve original bind transforms or explicitly remap the skeleton; do not assume Mixamo local axes.
- Source FBX texture references include historical absolute TGA paths. Resolve locally to the included PNG files and avoid requesting omitted maps.
- The opacity texture includes color plus alpha for hair/eyes. Treat color textures as sRGB and retain alpha. For non-metal clothing/skin use neutral white material color.

These are preauthored character models, not photos or likenesses of this company's employees. `build_human_assets.cjs` converts the original FBXs to the two runtime GLBs, normalizes centimeters to meters, remaps joint names, preserves bind transforms while separating leg and head hierarchies, and bakes an authored walking cycle. `GENERATED.json` records output hashes. The runtime `human-rig.js` adapts sitting, reaching the keyboard and discussion gestures to this skeleton. `qa_human_office.cjs` verifies both characters and office-to-meeting-to-office transitions in the browser.

Runtime GLBs reference six ordinary same-origin PNGs in the adjacent `*_textures/` folders. `externalize_human_textures.cjs` extracts the exporter's images without modifying their orientation, removes unused embedded image buffer views, and remaps geometry/animation views. Texture filenames contain content hashes. Do not deploy these GLBs without their texture folders. This avoids GLTFLoader's temporary `blob:` image URLs, which the production Content Security Policy disallows. The scene verifies that every avatar material has a loaded image; `test_human_assets.cjs` validates hashes/references, and browser QA now reuses the live production CSP and fails on console texture errors.
