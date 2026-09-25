const api=require('../../utils/api');
Page(require('../../utils/effects-page')({
  data:{origin:'尚未设置公司服务',development:false,platformMessage:'',opening:false},
  onShow(){
    const config=api.connection();let origin='尚未设置公司服务';
    if(config.baseUrl){try{origin=api.normalizeUrl(config.baseUrl,!!config.development);}catch(_){origin='当前服务地址无效，请联系公司管理员核对。';}}
    this.setData({origin,development:!!config.development});
  },
  platformPrivacy(){
    if(this.data.opening)return;
    if(typeof wx.openPrivacyContract!=='function'){
      this.setData({platformMessage:'当前微信版本无法打开平台隐私指引，请更新微信或向运营方获取正式版本。本页不代替平台指引。'});return;
    }
    this.setData({opening:true,platformMessage:''});
    const finish=message=>this.setData({opening:false,platformMessage:message});
    try{
      wx.openPrivacyContract({
        success:()=>finish('已打开微信平台提供的隐私指引。查看不代表你已授权新增数据处理，也不代表本页的待确认事项已完成。'),
        fail:()=>finish('暂时无法打开平台隐私指引，尚不能核验其发布状态。请联系运营方确认后再使用真实资料。')
      });
    }catch(_){finish('暂时无法打开平台隐私指引，尚不能核验其发布状态。请联系运营方确认后再使用真实资料。');}
  }
}));
