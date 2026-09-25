# 微信接入与验收说明

核验日期：2026-09-25。文档用于单企业独立实例的小程序开发与接入，不能作为“已上线”或“已通过微信审核”的证明。

部署状态续记截至 2026-09-26 02:42:16（北京时间）：真实证书文件已安装，同身份 keypair / DPAPI / Caddy 配置、默认系统验证的回环 TLS 1.3 握手及本次在线吊销复查通过。setup 已恢复且仅回环 8878，80/443/18443 无监听、计划任务为 0。此进度不代表公开 HTTPS、真实微信登录或发布已经完成，也不保证未来及所有客户端校验结果，详情见文末最新续记。

## 官方资料核验方式

本次官方网页在网页搜索工具中未能打开；随后使用只读 HTTPS 请求直接读取 `developers.weixin.qq.com` 的正文，以下链接均得到 HTTP 200，标题与正文内容相符。没有使用二手文章替代官方规则。`code2Session` 旧文档地址已跳转到接口目录，下面给出实际有效的现行页面。

| 事项 | 官方页面 | 本项目采用的要求 |
|---|---|---|
| 微信身份登录 | [小程序登录](https://developers.weixin.qq.com/miniprogram/dev/framework/open-ability/login.html) | 客户端取得临时 code 交给服务端；code 只使用一次；`session_key` 留在服务端；业务登录态由本系统管理 |
| 身份凭证校验 | [小程序登录凭证校验 code2Session](https://developers.weixin.qq.com/miniprogram/dev/server/API/user-login/api_code2session.html) | 仅后端请求 `/sns/jscode2session`，提交 AppID、AppSecret、code、`authorization_code`；处理失效 code、频率限制与错误响应 |
| 网络与域名 | [网络使用说明](https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html) | 正式 request/upload/download 使用已配置 HTTPS 域名，WebSocket 使用 WSS；域名、证书、端口需一致；官方要求域名备案，IP/localhost 不作为正式域名 |
| 上传协议 | [wx.uploadFile](https://developers.weixin.qq.com/miniprogram/dev/api/network/upload/wx.uploadFile.html) | 使用 HTTPS POST multipart/form-data；客户端检查 HTTP 状态码，并解析字符串响应；临时本地文件路径不能当服务端路径保存 |
| 订阅消息 | [wx.requestSubscribeMessage](https://developers.weixin.qq.com/miniprogram/dev/api/open-api/subscribe-message/wx.requestSubscribeMessage.html) · [订阅消息指南](https://developers.weixin.qq.com/miniprogram/dev/framework/open-ability/subscribe-message.html) | 由用户点击等允许的场景触发订阅；模板在账号后台配置，服务端按实际授权发送；不将“永久保持选择”当无限发送权限 |
| 隐私声明 | [填写说明](https://developers.weixin.qq.com/miniprogram/dev/framework/user-privacy/) · [声明内容与接口对应关系](https://developers.weixin.qq.com/miniprogram/dev/framework/user-privacy/miniprogram-intro) | 选图片/视频、聊天文件、麦克风等分别对应处理信息，需按实际功能填写用途、保存期限、用户权利联系渠道；不照搬示例公司的说明 |
| 隐私授权 | [wx.requirePrivacyAuthorize](https://developers.weixin.qq.com/miniprogram/dev/api/open-api/privacy/wx.requirePrivacyAuthorize.html) | 这是辅助接口，基础库 2.32.3 起支持；可在真实隐私接口前处理授权；同意/拒绝均有实际分支，不能先收集后补弹窗 |
| 测试账号 | [申请测试号](https://developers.weixin.qq.com/miniprogram/dev/devtools/sandbox.html) | 测试号可用于开发工具和真机预览；开发者需自行扫码申请或登录；测试号体验不等于企业正式发布 |
| 工具命令 | [命令行 V2](https://developers.weixin.qq.com/miniprogram/dev/devtools/cli.html) | 调用项目预览、上传、自动化需工具服务能力；官方要求在设置中启用服务端口；上传必须具备相应登录与项目权限 |

平台规则可能变化，正式提审时需再核对这些官方页面及该 AppID 的后台提示。本文不推断企业目前已获得某类目、长期订阅消息或特定接口权限。

## 本机工具实测

已找到：

```text
D:\Program Files (x86)\Tencent\微信web开发者工具\cli.bat
```

本次执行 `cli.bat --lang zh -h`、`preview -h`、`auto -h` 均成功、退出码 0，列出了 `open`、`preview`、`upload`、`auto` 等命令。主程序文件版本 `2.02.0`；安装目录卸载器版本 `2.02.2608070`，仅作本机文件元数据记录，不据此宣称工具属于哪个发布渠道。

该安装的帮助还显示可使用 `WECHAT_DEVTOOLS_CLI_TOKEN` 配置 CLI 访问令牌。令牌若启用，仅通过本机环境配置；不写进项目文件、不记录进日志。

**本次工具检查没有打开图形窗口、扫码登录、取得账号信息、开启服务端口、上传代码或安装任何软件。** 所以当前只能确认 CLI 存在且帮助可用，不能确认项目编译、真实登录或发布成功。

准备好工程后，可在 PowerShell 使用以下检查命令；`$projectPath` 应指向包含 `project.config.json` 的小程序目录：

```powershell
$wechatCli = 'D:\Program Files (x86)\Tencent\微信web开发者工具\cli.bat'
$projectPath = (Resolve-Path '.\miniprogram').Path
& $wechatCli --lang zh -h
& $wechatCli preview -h
# 以下命令可能启动工具，需要已登录账号及项目权限：
& $wechatCli open --project $projectPath
& $wechatCli preview --project $projectPath
# 自动化参数以本机工具帮助与兼容测试为准：
& $wechatCli auto -h
```

`preview` 会生成供指定账号体验的代码包/二维码，不等于正式发布；`upload` 会向微信平台写入开发版本，应在代码和版本说明完整后按发布安排执行。不要把工具命令帮助的成功退出码写成业务验收成功。

版本差异：官方 CLI 网页示例含 `auto --auto-port`，但本机 `auto -h` 未列出该参数，而显示 `--trust-project`、`--test-ticket`、`--ticket`。自动化运行前需按此安装版本进一步验证；本次没有尝试运行自动化，也未读取登录票据。

## 三种运行状态要明确区分

| 状态 | 可做什么 | 不代表什么 |
|---|---|---|
| 显式演示 | 看四页布局、模拟交互，用虚构数据走操作步骤 | 不代表已读到真实企业资料或 AI 正在执行 |
| 开发工具连接本机服务 | 在同一台电脑受控验证接口、开发会话、任务与审批 | 不代表手机能访问电脑的 `127.0.0.1`，也不代表具有微信正式身份登录 |
| 正式 AppID + HTTPS 服务 + 真机 | 绑定授权企业用户，在受控环境验证真实流程 | 仍需平台审核和企业试点验收，不自动成为多租户云产品 |

开发工具允许临时跳过域名与证书校验；官方要求配置好后关闭跳过选项再测。局域网 IP 存在官方特例，但手机的 `localhost/127.0.0.1` 仍是手机本身，不能据此连接电脑。项目当前本机服务还有限制监听地址和来源校验，不能仅改 URL 就宣称真机已接通。

## 服务端身份与网络接入

本轮代码接口约定如下，实际可用状态必须由集成测试验证：

| 路径/配置 | 作用与限制 |
|---|---|
| `miniprogram/` | 客户端工程路径，导入此目录 |
| `/api/mobile/v1/` | 移动接口统一前缀，与桌面 Cookie 登录分开 |
| `POST /api/mobile/v1/auth/pair` | 开发配对，必须 `AI_OFFICE_MOBILE_DEV=1` 且请求来自真实回环地址；凭桌面管理员生成的 5 分钟一次性邀请建立会话 |
| `POST /api/mobile/v1/auth/wechat` | 服务端交换微信 code；首次以一次性邀请绑定企业，已绑定身份再次登录 |
| `WECHAT_APP_ID` / `WECHAT_APP_SECRET` | 正式身份校验的服务端环境配置；Secret 不写入小程序 |
| 独立 Bearer 会话 | 24 小时有效、数据库仅存哈希；角色 `owner` / `viewer`，退出/撤销由服务端处理 |
| `/decision` 与 `/review` | 前者仅信息/通知的已阅、稍后处理；后者为带成果版本哈希的验收通过/返工。付款、正式报价和签约继续在桌面处理 |

1. 正式 AppID 放在小程序配置中；AppSecret 只存服务端环境/凭据存储。不可置于 JS、配置样例、Git、二维码、下载包或聊天。
2. 小程序 `wx.login` 获取临时 code，发给本项目服务端。服务端向微信校验，并仅在已有企业授权/成员绑定有效时颁发本系统会话。
3. 使用随机可撤销令牌；后端只存令牌哈希，验证有效期、成员状态和权限。不能允许客户端指定 OpenID、角色或企业 ID 来完成登录。
4. 明确初始老板如何绑定，例如本机管理员生成短期一次性配对记录，由受控流程完成确认；微信登录成功本身不授予管理员权限。
5. 只开放小程序需要的接口。现有桌面默认本机管理员模式和完整状态接口不能直接通过代理公开。反向代理也不应悄悄绕过原有来源/CSRF校验。
6. 正式接入前准备已配置的 HTTPS 域名、完整有效证书链、可信代理策略、限流、监控和脱敏日志；下载权限也由后端检查。

网络层收到 HTTP 401/403/4xx/5xx 仍可能进入微信请求的 `success` 回调，必须检查 `statusCode` 后判断业务成功。生成式任务采用异步任务编号，避免超过手机请求时限；进入后台暂停轮询，回前台刷新。

## 文件、隐私与提醒

用户选名片照片或聊天文件后才上传。照片、文件选择、录音按实际使用接口处理隐私授权；初版未做语音时不先索取麦克风权限。公司资料默认仅用于授权企业任务，是否发送给模型服务及实际接收方应在部署与隐私说明中如实说明。

上传与预览需完成文件大小、扩展名及内容类型检查、授权下载与错误显示；OCR 提取的公司、电话、姓名作为待核对字段。用户拒绝文件或照片授权时，文字交办与已有资料浏览仍可继续。

“我要接收本任务完成提醒”可以作为订阅入口，不能每次打开首页自动索取提醒权限。实际模板 ID、适用类目和授权次数以对应小程序账号为准；首次未接通提醒时展示站内状态，不宣称每天 8:30 必然推送微信消息。

## 正式接入前待补齐的信息

**历史快照（截至 2026-09-26 00:43）：以下下载/安装状态仅对应当时，当前已完成项以本文开头及文末 02:42 最终复查为准。** AppID 为 `wxdce8ba742025413d`，域名为 `xianxiao.wang`；上海 Windows 主机已安装，普通服务身份、公司实例、应用登录、生产绑定及同身份 AppSecret 解密预检已通过。用户确认系统、域名、小程序归属王贤孝个人；自行查看微信后台后反馈“小程序备案审核中，工具 > 办公类目已通过”。此项按用户报告记录，非助手独立平台核验，不等于版本审核或发布通过。域名个人备案仍在腾讯云初审；DNS TXT 已保存、免费证书 `b5HMpYQy` 已签发，但内置浏览器未取得下载包，真实证书文件仍待安装和验证。真实微信登录待测，`https://api.xianxiao.wang` 仍不是已上线接口。微信公众平台自动操作被当前浏览器站点安全策略阻止，后续平台核验与提交需用户在官方后台完成，不绕过该限制。

- 已有 AppID 的开发者权限及实际提审功能与已选“工具 > 办公”类目的匹配；小程序备案待审核结果。AppSecret 已由用户在服务器设置，不需要发送到聊天。
- 服务部署地点、域名及有效 HTTPS 证书；域名配置和备案等以微信后台要求核验。
- 首位老板的身份绑定方式、邀请/解绑规则、会话撤销和备份管理员。
- 实际调用的用户信息接口、隐私说明的主体与联系方式、保存期限和删除请求处理路径。
- 订阅模板与提醒范围（可后置）；Android/iOS 真机及验收人。

这些信息缺失时继续完成工程、模拟和隔离后端测试，在记录中写清未覆盖项；不能把缺失信息假设为已配置。

## 证书安装与微信接入边界续记（2026-09-26 02:35）

上文 00:43 的下载阻塞为历史状态。随后用户从官网取得 `api.xianxiao.wang_nginx.zip`（12,447 字节，SHA256 `9B77B7DC459BA1D876A93F1DA8FDA4ABDDDC0DF2A97A700F0BDAA2C4EB2E4F44`），01:32:53 上传证书 ZIP、01:41 上传三份 ops 脚本。因文件管理保留 staging ACL，01:43/01:45 默认只读预检拒绝且未写入。01:46 仅按既有三主体收窄四个新文件的 ACL 并回读通过后，默认预检 `CHECK_PASSED`；01:47:16—18 实际安装输出 `INSTALLED`，退出码 0。

本地电脑对实际证书 SAN、日期、链与信任核验通过，到期时间已核对为北京时间 2026-12-24 22:59:59。云机器 01:48 在禁止 AIA/根下载时报告 `PartialChain`、`RevocationStatusUnknown`、`OfflineRevocation`，不能称为云端已信任。02:35 实际 AIOfficeSvc 保留控制台运行 `Check-InstalledTlsAsService.ps1`，metadata、同用户 DPAPI、keypair 和 Caddy `Valid configuration` 均通过，没有启动正式服务。私钥不输出正文或摘要；详细执行 ID 与公钥摘要仅见内部部署实证。

**02:35 历史状态：** 当时回环真实 TLS 握手正在开展，尚未取得结果；实际成功结果和在线吊销复查见下方 02:40 / 02:42 续记。真实微信身份登录还需在正常 HTTPS、合法域名及对应平台条件具备后单独实测；本地 DPAPI 可解密或 Caddy 可加载证书都不证明 `code2Session` 成功。

网站 ICP 订单 `30179033848452694` 仍为浙江王贤孝个人、腾讯云初审中。AppID `wxdce8ba742025413d` 的“小程序备案审核中、工具 > 办公类目已通过”按 2026-09-26 用户自行查看后台后的报告记录，非助手独立核验，类目通过不等于备案、版本审核或发布通过。当前没有公开 80/443、业务 A/AAAA 或持久计划任务；未进行公网接通、真实微信登录和正式发布的成功确认。

**02:40 握手结果续记：** 02:40:24—约 02:40:35，实际 AIOfficeSvc 的 `Test-LoopbackTlsAsService.ps1` 返回 `passed=true`、TLS 1.3、HTTP 200、预期静态正文匹配、SNI `api.xianxiao.wang` 和默认系统证书校验 true，叶证书摘要与安装值一致。失败字段为空，清理成功，测试端口关闭，公网 80/443 未变。没有手工导入根证书或跳过验证；Windows 默认验证可能按自身机制获取或缓存信任链，此前禁 AIA/根下载时未构建完整链不能等同于包缺中间证书。本次不证明在线吊销检查通过，在线复查结果和 02:41 恢复 setup 后的最终读回另待追加；真实微信登录与公开发布仍需独立验收。

**02:42:12—16 最终复查续记：** TAT `inv-u94q01gaqm` / `invt-u94q01gaqn` 的原公钥脚本保持禁 AIA/根下载、显式 `OnlineRevocation`，本次 SAN、日期、链顺序、完整性、系统信任与在线吊销检查通过，`passed=true`、`chainStatus=[]`、`errors=[]`、`revocationRequested=true`，退出码 0。01:48 受限审计失败已有后续成功复查；不保证未来或所有客户端结果。原 setup 回读为正确 AIOfficeSvc 身份、`127.0.0.1:8878`、PID 7352，手机接入页 200、未登录 `/api/state` 401；80/443/18443 均无监听，计划任务为 0。业务 A/AAAA、公网和持久服务仍未启用；备案、正式微信登录和版本发布继续分别验收。
