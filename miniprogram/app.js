const api = require('./utils/api');
App({
  onLaunch() { api.initialize(); },
  globalData: { version: '0.1.0-dev', product: '企业 AI 团队' }
});
