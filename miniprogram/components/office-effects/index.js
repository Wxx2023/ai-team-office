const fx=require('../../utils/effects');
Component({
 properties:{title:{type:String,value:'工作空间'},floating:{type:Boolean,value:false}},
 data:{enabled:false,navTop:32,navHeight:48,navBottom:84,titleWidth:240,canBack:false,scrolled:false},
 lifetimes:{attached(){this.readPreference();this.measure();}},
 pageLifetimes:{show(){this.readPreference();}},
 methods:{
  readPreference(){const saved=wx.getStorageSync(fx.MOTION);const enabled=saved===true;this.setData({enabled});this.triggerEvent('ready',{enabled});},
  measure(){const info=wx.getWindowInfo?wx.getWindowInfo():wx.getSystemInfoSync();let menu;try{menu=wx.getMenuButtonBoundingClientRect();}catch(e){}const layout=fx.geometry(info,menu);this.setData({navTop:layout.navTop,navHeight:layout.navHeight,navBottom:layout.navBottom,titleWidth:layout.titleWidth,canBack:typeof getCurrentPages==='function'&&getCurrentPages().length>1});},
  toggle(){const enabled=!this.data.enabled;wx.setStorageSync(fx.MOTION,enabled);this.setData({enabled});this.triggerEvent('motionchange',{enabled});},
  scroll(top){const scrolled=top>12;if(this.data.scrolled!==scrolled)this.setData({scrolled});},
  back(){if(this.data.canBack)wx.navigateBack({delta:1});else wx.switchTab({url:'/pages/today/index'});}
 }
});
