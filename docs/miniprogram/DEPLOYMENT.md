# 单企业小程序 Windows HTTPS 部署

更新时间：2026-09-26 02:42:16（北京时间）。云端程序安装、AIOfficeSvc 普通身份、公司初始化、应用管理员登录、生产实例绑定与同身份微信 DPAPI 预检均已通过。真实证书已安装；同身份 metadata / DPAPI / keypair / Caddy validate、正确 SNI 和默认系统校验的回环 TLS 1.3 / HTTP 200，以及 02:42 本次在线吊销复查均通过。01:48 受限离线审计失败保留为历史，已取得后续成功复查，不能推断为证书包缺中间证书或保证所有客户端永远通过。setup 已恢复为仅回环 8878、正确服务身份；80/443/18443 无监听，计划任务为 0。域名个人备案仍在腾讯云初审；用户报告小程序备案审核中、“工具 > 办公”类目已通过。未启用业务 A/AAAA 或公开服务，正式公网 HTTPS、真实微信登录与小程序发布仍未完成。

## 已知资源与缺口

| 项目 | 当前状态 |
|---|---|
| 小程序 AppID | `wxdce8ba742025413d`；按用户确认的王贤孝个人主办继续。2026-09-26 用户自行核对后台后反馈：小程序备案审核中，“工具 > 办公”类目已通过。此项为用户报告，非助手独立平台核验，也不代表版本审核或正式发布通过 |
| 已购买域名 | `xianxiao.wang`；实名王贤孝，现有浙江个人备案订单 `30179033848452694` 已提交、腾讯云初审中，未获得备案号；与最新个人主办者指示一致 |
| 拟使用的 API 地址 | `https://api.xianxiao.wang`；当前只是地址规划 |
| 实际云实例 | `lhins-0osrb0yw`，上海五区，公网 IPv4 `123.206.210.114`；控制台状态运行中，到期日 `2026-12-25` |
| 主机规格 | Windows Server 2025、2 核 8 GB、80 GB SSD、7 Mbps；所选套餐含 800 GB 流量，自动续费此前选择关闭 |
| 费用核实边界 | 主机方案 3 个月 285 元；付款前最后结算页显示 318 元，含 DDoS 25 元与 EO 8 元。尚未查最终账单，不把 318 元写成已核实实付 |
| DNS / HTTPS | `_dnsauth.api` TXT 已保存；证书 `b5HMpYQy` 已签发并安装，实际到期时间为北京时间 2026-12-24 22:59:59。同身份 keypair / Caddy 配置、默认系统验证的回环 TLS 1.3 握手及本次在线吊销复查通过；公网未启用，业务 A/AAAA 未添加 |
| 云端应用进度 | 已核验 154 个源码文件、3 个依赖、普通身份、公司初始化、应用账号、生产绑定和同身份 AppSecret 解密；持久服务、正式 DNS/HTTPS 及真实微信登录待完成 |
| 当前本地后台 | Windows 单企业独立实例，默认只监听回环地址 |
| 凭据与模型 | 现有密钥存储依赖 Windows 当前用户 DPAPI；云端需重新配置自己的模型凭据 |

云端安装阶段已核验：版本 `0.4.0-dev.1`，健康接口和本机页面返回 200，未登录移动接口返回 401，Caddy 配置校验退出码 0；该轮结束后 80/443/8765/8878 无监听。后续 23:18 已在 AIOfficeSvc 身份启动仅回环 8878 的 setup 并暂停 AI 工作线程。当时尚未进行真实微信登录、证书签发或公网验收；之后证书签发与安装的实际进展见本文最新续记，不回写为早期阶段已完成。

DNSPod 的免费 DNS 解析用于设置 A/CNAME 等记录、把域名指向主机或负载均衡。它不提供运行 Python、保存企业数据库和持续执行 AI 工作的主机。域名注册、DNS、HTTPS 证书和应用服务器是需要分别落实的环节；不能因为 DNS 免费就把服务器视为已经具备。[DNSPod 官方产品介绍](https://docs.dnspod.cn/dns/product-description/)

最新个人主办决定、现有备案订单及实际类目核查见内部记录 `上线主体与备案待办-2026-09-25.md`（不随通用安装包分发）。该文已修订此前对过户、主体变更的过度推断；按王贤孝个人路径继续，保留正在审核的订单，不再把公司执照/法人资料列为当前必要项。

## 第一家企业的建议拓扑

先沿用 Windows 独立实例与现有 Python 后台，单独部署受控的 TLS 反向代理；不在本轮把现有 Windows 应用直接搬到 Linux 云服务器或微信云托管。后者需要另做凭据存储、路径、原始文件、模型运行方式、后台进程及备份适配，不能仅换一个启动命令。

```text
老板的微信小程序
  │ HTTPS，独立移动会话
  ▼
api.xianxiao.wang:443
  │ TLS 代理：精确允许移动业务路径，其他路径一律拒绝
  ▼
Windows 试点主机的 127.0.0.1:<独立后台端口>
  │ 业务鉴权、角色判断、数据校验、审计
  ▼
这一家企业的数据库、资料与模型配置
```

这只是首家企业的部署方案，不等于共享云平台。同一台服务器若以后承载第二家企业，必须独立进程、数据目录、模型凭据、端口和域名/路由配置，并检验跨实例不可访问，不能仅让客户端传不同的企业编号。

## 按顺序落实

1. **主机已创建，继续核对费用与运维信息。** 当前目标为 `lhins-0osrb0yw`（上海五区，`123.206.210.114`）。核对最终账单、自动续费、维护人及备份地点，再按下述步骤部署应用。开发电脑目前的局域网地址不能作为互联网部署地址。
2. **建立干净企业实例。** 从审阅后的源码与依赖建立专用运行目录、专用 Windows 用户及业务目录；不要复制个人电脑的 `data/`、整个 Codex 配置或用户 DPAPI 密钥。仅在用户授权时迁移必要业务备份，并重新设置服务账号可访问的资料与模型密钥。
3. **完成应用生产接入开关。** 明确关闭 `AI_OFFICE_MOBILE_DEV`；部署环境拒绝开发配对接口。后台保持回环监听，禁止直接从公网访问 Python 端口。开启桌面企业账号模式并妥善设置管理员，后台管理通过受控本机/运维入口进行。
4. **先核现有备案订单及真实主体，再启用业务 DNS/HTTPS。** 域名个人备案正在腾讯云初审；小程序据用户反馈也已提交、审核中，不重复提交或擅自撤单。期间继续 DNS 验证证书与服务器本地部署；正式业务解析、公开 Caddy 入口待适用备案条件通过后启用。手动证书已安装，同身份配对、Caddy 配置、默认系统证书验证的回环握手及本次在线吊销复查通过；公网验收仍须单独取得结果。
5. **部署路径受限的 TLS 反代。** 只代理明确允许的 `/api/mobile/v1/` 业务端点，逐项列出允许的方法；拒绝桌面页面、`/api/state`、`/api/export`、资料库原始路径、配置、管理与开发配对入口。未知路径默认拒绝。不要写“任何 URL 都转发到本机”的通用配置。
6. **校验身份与代理信任。** 客户端提交的 `Forwarded` / `X-Forwarded-*` 不可直接认定为可信来源。反代会使后台看见回环请求，因此“请求来自回环”不能单独当作生产环境管理员凭据；开发配对开关必须关闭，移动身份在业务接口逐次验证。
7. **设置微信正式环境。** 将实际 HTTPS 地址配置为 request、uploadFile、downloadFile 等已启用能力的合法域名。AppSecret 仅由部署负责人通过服务器安全配置设置；日志不记录 Secret、code、业务令牌或请求的完整敏感内容。
8. **完成真机与回归验收。** 关闭域名跳过调试，在 iOS/Android 手机使用移动网络分别验证；通过后再准备微信版本上传和审核材料。

已选用 Caddy 官方核心版作为 TLS 入口。提供的配置限制请求体 50,000 字节、请求头 16 KB、读写超时和最多 32 条后端连接，不把桌面 Cookie 或 X-Office-Token 传给后台。仅允许 5 个 GET、10 个 POST 精确路径；开发配对和未知端点一律 404。Caddy 原生路径匹配默认精确匹配，命名 matcher 将方法与路径联合约束。[Caddy matcher 文档](https://caddyserver.com/docs/caddyfile/matchers)、[请求体限制](https://caddyserver.com/docs/caddyfile/directives/request_body)

当前没有增加第三方限流插件。现有移动登录 12 次/5 分钟、无效令牌 30 次/5 分钟限制在反代后按同一回环来源聚合，不能称为逐公网 IP 限流；这会使恶意登录影响该企业其他用户。公开推广前应在选定云入口验证逐来源限流/防滥用与告警。当前方案适合少量已邀请用户的单企业试点，不承诺抗攻击容量。

## 主机与目录

实际实例已经创建并运行：**`lhins-0osrb0yw`，上海五区，`123.206.210.114`，Windows Server 2025，2 核 8 GB，80 GB SSD，7 Mbps，到期日 2026-12-25**。所选套餐含 800 GB 流量，自动续费此前选择关闭。主机方案为 3 个月 285 元，付款前最后结算页显示 318 元（另有 DDoS 25 元、EO 8 元）；最终账单尚未核验，不能据此确认实际支付或各附加服务的最终开通状态。

该规格用于少量已邀请用户、低并发、仅调用云端模型 API 的首家企业试点，不部署 Ollama 或本地模型。须在实际主机监测 CPU、内存、剩余磁盘、月流量与并发响应，再确定扩容；不承诺未经压测的用户数量或吞吐量。服务用专用非管理员账号运行，管理员仅处理环境安装和必要运维。

建议目录如下，应用与运行数据分离：

```text
C:\AI-Office\app\                  审阅后的源码，包含 deploy\windows
C:\AI-Office\venv\                 此实例 Python 环境
C:\AI-Office\tools\caddy.exe        校验过的官方 Caddy
C:\AI-Office\instances\junyu\        全新目录，脚本负责首次创建
  .ai-office-hosted-instance.json  域名、端口、企业绑定，不存密钥
  Caddyfile                       精确 API 白名单
  data\                           这一家企业的数据库及 DPAPI 凭据
  certificates\                   Caddy 证书和 ACME 状态，需持久保存
```

运行账号需要读取源码、执行 Python/Caddy，并仅对自己的实例目录有写权限。实例、证书、资料与备份目录的 NTFS ACL 仅授予该账号及必要的本机管理员/SYSTEM；不要授予 Everyone 或 Users 读取。运行账号配置的 DPAPI 密钥不能换成另一个账号或 LocalSystem 直接读取。脚本不修改 ACL、防火墙、DNS 或账号，部署负责人须在实际主机核验。

## 可执行的初始化与预检

### 腾讯云自动化助手引导（新主机）

已准备 `deploy/windows/Bootstrap-TencentWindows.ps1`，适合新购 Windows 主机的 PowerShell 远程命令。先把**已审阅、不含公司资料和凭据的后台源码发布 ZIP**放到服务器本地，再从独立发布记录核对它的 SHA256。ZIP 必须包含完整 `release-manifest.json` 与部署模块；原来未包含部署模块的旧试点包会被拒绝。不要把整个开发目录、私有仓库凭据、公司数据备份一起上传。

本次实际安装包为 `企业AI团队工作台-0.4.0-dev.1-黑绿工作空间与HTTPS部署版.zip`，大小 **12,756,454 字节**，SHA256 为 `a58863e809299bdeb0002370edec96c23973a29b69ce886df4f134a521e98d62`。云端哈希、154 个文件、manifest 和 CRC 已在 20:25:56–20:25:57 验证通过；发布 ZIP 保持原样，本文的后续更新不回写该 ZIP。

**本次使用独立的 PowerShell 5.1 修正版执行安装。** 原 ZIP 内的 Bootstrap 使用 `python -c`，在 PowerShell 5.1 下存在引号兼容问题。修正版将两处源码改为标准输入并增加官方离线依赖入口，源仓库已修复。云端实际执行 `C:\AI-Office\incoming\Bootstrap-TencentWindows-PS51.ps1`，SHA256 `6ca8916ee7165154f37cb374bf2ff704ba0044f34fed0606df128236e04d7282`。不要使用冻结 ZIP 内的旧 Bootstrap 重试；当前安装已完成，后续只继续本机配置。

脚本优先复用现有 64 位 Python 3.12—3.14（需 venv）；没有时才从 python.org 固定 URL 下载 **Python 3.13.15 Windows 64 位安装器**，核对官方 SHA256 `edec09c4853aeae9ac36efb8c9f95b6b8e2fee65eee56d9767a8b7c69c574403`，并要求有效的 Python Software Foundation Authenticode 签名。任一核验失败即停止，不执行安装器。[Python 官方版本与校验值](https://www.python.org/downloads/release/python-31315/)

在腾讯云自动化助手中选择 PowerShell，把已审核脚本内容粘贴为命令，并为参数指定**本地 ZIP 路径及本次实际 SHA256**；也可上传脚本后按以下示例运行。示例的 SHA256 占位值必须替换，脚本不会接受占位字符串：

```powershell
& 'C:\AI-Office\incoming\Bootstrap-TencentWindows.ps1' -SourceZip 'C:\AI-Office\incoming\reviewed-server-source.zip' -SourceSha256 '<填入本次已独立核对的64位SHA256>'
```

脚本会逐文件校验 manifest 和 ZIP CRC，拒绝符号链接、路径穿越、同名大小写冲突、运行数据目录、密钥文件及缺失部署模块，然后创建 `C:\AI-Office\app`、隔离 Python 环境和 `C:\AI-Office\instances\junyu`。任何目标安装目录已经存在时停止，不覆盖或清空现有数据。默认仅从官方 PyPI 安装二进制包；离线模式同时指定 `-OfflineDependenciesZip` 和 `-OfflineDependenciesSha256`，验证精确文件清单、固定 wheel 摘要与大小、来源及 requirements 后，使用 `--no-index --require-hashes` 安装。本次使用已核验的离线包，SHA256 `218dc577ee95a22f9a2615beedd0297f5d834f22dd284029852343504a149303`。失败时保持服务未启动，先检查部分安装状态，不要删除目录强行重试。

**上传目录可以预先存在。** 已逐行核对冻结脚本：`C:\AI-Office` 只做链接/junction 检查；拒绝复用的三个目标是 `app`、`venv` 和 `instances\junyu`。所以普通的 `C:\AI-Office\incoming` 已存在并存放待安装 ZIP/脚本不会阻止引导，也不会被清理。若该路径是链接、安装目录已经存在或发布包哈希不符，脚本仍会按设计停止。

需要只验包时，可额外传 `-CheckOnly -PythonPath '<现有python.exe完整路径>'`；这个模式不安装、不解压、不创建实例。没有合格的现有 Python 时只读检查会停止。

**自动化助手执行阶段只安装代码和运行环境。** 不创建 Windows/应用管理员、不设置密码或密钥、不启动后台或 Caddy、不写 DNS、不改防火墙、不打开公网。自动化助手可能以 SYSTEM 执行，不能在该身份下填写 AppSecret 或模型密钥；完成后必须切换到选定的专用运行用户配置 DPAPI 与公司资料。引导完成会明确输出 `READY_FOR_LOCAL_SETUP`，这不代表已经上线。

修正版已通过 24 项 Bootstrap 回归与 12 项部署边界测试，包含真实 PowerShell 5.1/PowerShell 7、完整只读预检和不合格离线 ZIP 拒绝案例。20:26:37–20:26:50 在实际云主机安装成功，Python 为 3.13.15/64 位，3 个依赖安装成功且 `pip check` 通过。下文是手动安装的等效步骤，**本实例已经运行引导脚本，跳过重复的 venv/prepare，只继续同用户 setup**。

### 手动初始化或继续本地配置

**专用账号与目录权限已在云端完成核验（2026-09-25 21:59）。** 用户创建 `AIOfficeSvc` 后，21:51 的只读检查确认其启用且不属于管理员组；随后按既定配置取消残留的首次登录强制改密选项，没有代设或重置密码。21:55–21:56 完成 ops 附件及全部文件摘要核验、5,262 项目录权限只读预检；21:57:33–21:59:20 应用同一范围权限并逐项回读通过。账号只读程序、Python 和运维脚本，可修改 `instances\junyu`；Secondary Logon 已启动，仍为 Manual 启动类型。交互式管理员 PowerShell 的实际策略为 LocalMachine RemoteSigned，其余作用域 Undefined，未更改策略。22:06 已启动 runas 配置入口并停在用户输入既有 AIOfficeSvc 密码处；截至当时尚未确认普通账号后台启动、用户 profile、公司初始化或 DPAPI。当前已安装的 154 文件源码和原 ZIP 保持不变，新增运维脚本位于 `C:\AI-Office\ops`，不回写应用目录或伪造原 manifest。固定本公司域名和目录的 ACL/setup 脚本不进入通用客户交付包。

**专用用户 setup 后台已核验（2026-09-25 23:18）。** 23:17 runas 成功，专用控制台显示身份正确，运行模式为 `setup only; AI workers paused`。23:18:18–23:18:19 的 TAT 只读核验（`inv-t94i0ug60r` / `invt-t94i0ug60s`，退出码 0）确认：8878 唯一监听地址为 `127.0.0.1`，监听进程 PID 为 `1796`，所有者为 `10_0_0_3\AIOfficeSvc`；专用用户 profile 为 `Loaded=True`，完整路径仅保留内部实证；健康接口 `ok=true`、版本 `0.4.0-dev.1`。这是专用普通用户的本机配置后台验收，不代表持久任务、公网 HTTPS 或微信登录已完成，也不代表尚未填写的凭据已通过 DPAPI 解密检查。

**公司初次配置已通过正式接口保存并回读（2026-09-25 23:21:50–23:21:51）。** 通过服务器本机正式 `POST /api/company/profile` 完成初始化，全部字段回读一致：企业名称“乐清钧御新材料科技有限公司”，企业副名称“賢御實業控股有限公司”，行业“新材料与工业品”，管理员称呼“王贤孝”；公司资料目录为 `C:\AI-Office\instances\junyu\company-documents`，业务台账目录为 `C:\AI-Office\instances\junyu\business-ledger`，公司状态为 `ready`。公司资料尚空，尚未导入业务资料；“管理员称呼”仅为公司档案字段，不等于应用登录账号已创建。

**应用管理员和 AppSecret 已配置。** 用户已创建王贤孝 `wangxianxiao` 与总经理 `junyuxincai` 两个启用的 admin 账号；页面显示已启用账号模式并登录。23:53 用户确认 AppSecret 填写完成，实际界面也显示“配置已保存”。没有读取密码、AppSecret 或会话凭据。

**生产绑定与同身份 DPAPI 已验收（2026-09-26 00:00—00:02）。** 在保留的 AIOfficeSvc 控制台依次运行 `prepare_instance.py bind-company`、`prepare_instance.py check`、`run_instance.py --check`，分别实际显示已绑定、元数据通过、同用户微信 DPAPI 通过；没有启动公网监听或 AI 工作。其后恢复仅回环的 `--setup` 配置入口。该结果证明本地密文可由正确身份读取，不证明微信平台接受此凭据或真实登录成功；正式 HTTPS、持久计划任务、微信真机与发布仍待完成。

以下命令仅在**选定的部署主机**执行，不对现在公司的 8765 后台操作。先安装受支持的 Python 3.12+ 并将已审阅源码放入上述 app 目录；不要复制开发电脑 data/、protected/、Codex 登录状态或个人文件。

```powershell
Set-Location -LiteralPath 'C:\AI-Office\app'
py -3 -m venv 'C:\AI-Office\venv'
& 'C:\AI-Office\venv\Scripts\python.exe' -m pip install -r requirements.txt
& 'C:\AI-Office\venv\Scripts\python.exe' deploy/windows/prepare_instance.py prepare --instance-root 'C:\AI-Office\instances\junyu' --domain api.xianxiao.wang --port 8878
& 'C:\AI-Office\venv\Scripts\python.exe' deploy/windows/run_instance.py --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json' --setup
```

prepare 遇到已存在目录、源码目录、8765、链接/junction 或不合法域名会拒绝；不迁移数据、不启动服务。setup 仅监听 `127.0.0.1:8878`，自动工作线程暂停，开发配对强制关闭。在该服务器本地浏览器打开此地址，完成公司初始化、管理员和企业账号模式，在手机接入管理页填写 AppID、AppSecret、`https://api.xianxiao.wang`。AppSecret 直接存入该运行用户 DPAPI，不写到配置 JSON、聊天或脚本。模型凭据和资料目录也按这家企业实际需要重新配置；没有调用额度不会由部署脚本自动购买。

完成后在 setup 控制台按 Ctrl+C，再以**同一运行用户**执行：

```powershell
& 'C:\AI-Office\venv\Scripts\python.exe' deploy/windows/prepare_instance.py bind-company --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json'
& 'C:\AI-Office\venv\Scripts\python.exe' deploy/windows/prepare_instance.py check --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json'
& 'C:\AI-Office\venv\Scripts\python.exe' deploy/windows/run_instance.py --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json' --check
```

绑定只允许首次登记，企业 profile_id 改变会阻止正式启动。check 检查实际企业、管理员模式、AppID 和域名，确认 Caddyfile 未偏离生成白名单；第二个 check 还会验证当前 Windows 用户能解密微信密钥。它们不调用微信登录或模型，不证明密钥仍被微信接受。

## Caddy 安装、DNS 与 HTTPS

本轮验证固定使用官方 **Caddy 2.11.4 Windows amd64**。从 [官方发布页](https://github.com/caddyserver/caddy/releases/tag/v2.11.4) 下载对应 ZIP 与 checksums.txt，在解压和执行前对照发布方提供的 **SHA512**（该版本清单为 SHA512，不是 SHA256）。以下验证以已下载文件为前提，校验失败必须停止：

```powershell
$archive = 'C:\AI-Office\tools\caddy_2.11.4_windows_amd64.zip'
$checksums = 'C:\AI-Office\tools\caddy_2.11.4_checksums.txt'
$entry = @(Get-Content -LiteralPath $checksums | Where-Object { $_ -match '  caddy_2\.11\.4_windows_amd64\.zip$' })
if ($entry.Count -ne 1) { throw 'Missing or ambiguous official checksum' }
$expected = ($entry[0] -split '\s+')[0]
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA512).Hash -ne $expected) { throw 'Checksum mismatch' }
Expand-Archive -LiteralPath $archive -DestinationPath 'C:\AI-Office\tools\caddy-2.11.4'
& 'C:\AI-Office\tools\caddy-2.11.4\caddy.exe' validate --config 'C:\AI-Office\instances\junyu\Caddyfile' --adapter caddyfile
```

官方 `validate` 会解析并检查配置模块，但不会证明域名、公网访问或真实登录可用；本轮已实跑通过。[Caddy 命令行文档](https://caddyserver.com/docs/command-line)

主机、企业主体和域名 ICP 备案等前置条件完成后，再将 DNSPod `api` 的 A 记录指向该主机真实公网 IPv4。当前未备案阶段保持业务关闭，可先做证书 DNS 验证准备；按首次备案审核要求暂停/删除业务解析，不以证书签发替代备案通过。没有实际可用 IPv6 时不要创建 AAAA 记录。正式公网入口仅开放 TCP 80/443；后台 8878、当前电脑 8765 和管理入口不得直接开放，远程管理仅用受限运维来源。小程序自身备案及合法域名另在微信后台完成。[腾讯云备案审核要求](https://cloud.tencent.com/document/faq/243/19650)

生产 Caddyfile 使用域名站点，自动申请和续期证书并将 HTTP 引导至 HTTPS；标准 HTTP/TLS 验证需真实 DNS 和入口可达。`certificates/` 必须可写且持久保存，不要每次重启清空或在多个实例间混用。本配置关闭 Caddy 管理 API，配置更新通过受控停止/重启代理完成。[Caddy HTTPS 官方说明](https://caddyserver.com/docs/quick-starts/https)、[运行与管理](https://caddyserver.com/docs/running)

## DNS 验证证书的手动安装路径

新增运维 helper `stage_manual_tls.py`，用于提前准备腾讯云 DNS 验证证书对应的配置。它先完整核对冻结源码生成的原 `Caddyfile`，只生成独立 `Caddyfile.manual-tls`；允许的差异只有关闭证书自动管理及固定证书/私钥路径。拒绝路径逃逸、链接和不相同的既存候选，不覆盖原 Caddyfile 或冻结发布包。

经审阅的 helper 安装到服务器 ops 后，可在实例目录生成候选，不需要证书已经存在，也不会启动监听：

```powershell
& 'C:\AI-Office\venv\Scripts\python.exe' -B 'C:\AI-Office\ops\stage_manual_tls.py' stage --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json' --source-deployment-dir 'C:\AI-Office\app\deploy\windows'
```

正式证书需通过授权渠道放入 `certificates\manual\fullchain.pem` 和 `certificates\manual\private.key`。目录及私钥 ACL 必须只允许服务身份和必要的管理员/SYSTEM；不输出、上传 Git 或打包私钥。将上述 `stage` 改为 `check` 只证明候选一致和证书/密钥可配对加载，**不证明域名、有效期或公众信任链**。这些须另以正常 SNI、正常证书信任验证的回环 TLS 验收，再做实际公网验收，不能使用忽略证书错误选项。

只有明确采用手动模式时，后述任务注册才传 `-ManualTls`，预检和任务动作均锁定同一个候选。默认仍使用原自动模式。手动模式**不会自动续期**；90 天证书必须落实到期管理、替换固定文件、重新校验、受控重启和正常 TLS 探测。`admin off` 保留，不为续期开放 Caddy 管理 API。[Caddy TLS 配置](https://caddyserver.com/docs/caddyfile/directives/tls)、[自动 HTTPS 配置](https://caddyserver.com/docs/caddyfile/options)

**历史验收（截至 2026-09-26 00:15）：** 当时本地适配已通过 14 项临时证书/路径边界与打包依赖测试、23 项服务脚本测试及 8 项已有部署单元测试；本机 PowerShell 5.1 对服务脚本完成语法解析，未绕过执行策略。独立更新安装器另通过 8 组测试，并已在云端实际执行成功：2026-09-26 00:09 安装后逐文件摘要、Common 和 ACL 回读一致；00:15 生成候选配置且 Caddy adapt 通过，原 Caddyfile 未改。截至 00:15，真实证书、证书链及公网验收尚未完成；之后证书安装、回环握手和本次在线吊销复查已通过，见下方 02:42 最终复查，公网验收仍未完成。详细执行记录见部署实证。

**真实证书安装续记（2026-09-26 01:32—02:35）。** 用户官网下载的 `api.xianxiao.wang_nginx.zip` 为 12,447 字节，SHA256 `9B77B7DC459BA1D876A93F1DA8FDA4ABDDDC0DF2A97A700F0BDAA2C4EB2E4F44`。01:32:53 上传证书 ZIP、01:41 上传三份 ops 脚本后，01:43/01:45 默认只读预检发现文件管理保留 staging ACL，拒绝写入。01:46:24—26 仅将四个新文件按既有 Administrators/SYSTEM/AIOfficeSvc 三主体方案收窄权限并回读，默认预检 `CHECK_PASSED`；01:47:16—18 显式 Apply 输出 `INSTALLED`，退出码 0。公钥 fullchain 文件 SHA256 为 `9D1737E7906E88368CD94602F9EE9E5FBDD199777ECAEE02E23C2EBBE314813A`；私钥只做等值回读 true，不记录内容或摘要。上述是对 00:15 阶段之后进度的追加，原发布包未改。

本地电脑已从实际证书验证 SAN、日期、链和信任，到期时间为北京时间 **2026-12-24 22:59:59**。云机器 01:48 在禁止 AIA/根下载时仍报告 `PartialChain` / `RevocationStatusUnknown` / `OfflineRevocation`；不能据本地电脑通过便称云端可信。02:35 在实际 AIOfficeSvc 保留控制台运行 `Check-InstalledTlsAsService.ps1`，metadata / DPAPI / keypair 与 Caddy `Valid configuration` 均通过，未启动正式服务。完整执行 ID、叶证书公开摘要和上传过程保存在内部云部署实证，不含任何证书正文或私钥。

**02:35 历史状态：** 当时回环真实 TLS 握手正在验证，尚无结果；后续成功证据见下方 02:40 / 02:42 续记。正常 SNI/信任校验、测试进程收尾、公网验收和持久任务分别记录，不以配置检查替代。当前无公网 80/443、业务 A/AAAA 或服务计划任务；ICP 订单 `30179033848452694` 仍在腾讯云初审。

**02:40 回环握手结果续记：** 02:40:24—约 35 秒，在实际 AIOfficeSvc 身份运行 `Test-LoopbackTlsAsService.ps1`，输出 `passed=true`、TLS 1.3、HTTP 200、`staticBodyMatches=true`、SNI `api.xianxiao.wang`、`defaultSystemCertificateValidation=true`，叶证书公开摘要与已安装证书一致。`failure=null`、`cleanupFailed=false`、`testPortClosed=true`、`public80And443Unchanged=true`，测试完成并关闭独立回环端口。没有手工导入根或跳过验证；默认 Windows 校验可能获取/缓存信任链，不能据此前受限离线审计断言下载包缺中间证书，也不声明信任缓存绝无变化。该成功不证明在线吊销检查通过，后者正在另行复查；公网、微信登录和正式发布仍未验收。02:41 恢复原 setup 后的最终状态读回尚待追加。

**02:42:12—16 最终复查：** TAT `inv-u94q01gaqm` / `invt-u94q01gaqn` 在原公钥脚本仍禁 AIA/根下载、显式 `OnlineRevocation` 下，返回 `passed=true`，SAN/日期/链顺序/完整性/系统信任均 true，`chainStatus=[]`、`errors=[]`、`revocationRequested=true`，退出码 0。本次在线吊销与系统信任已通过，01:48 受限检查失败已有成功复查；不保证之后或所有客户端的结果。原 setup 同次读回为 `127.0.0.1:8878`、PID 7352、既定 AIOfficeSvc SID；`mobile-access.html` 200，未登录 `/api/state` 401；80/443/18443 无监听，计划任务数量 0。未启用公开服务或业务 A/AAAA，公网、真实微信登录、持久启动及备案/版本发布仍未验收。

## 首次启动与开机恢复

首次前台运行便于确认启动错误。以下两条分别在同一服务账号的两个控制台运行；后台回环验证可先开展，**生产 Caddy run 及 HTTPS 计划任务应在上述备案和正式 DNS 条件完成后执行**。实际执行 Caddy run 会开始监听公网和申请证书：

```powershell
& 'C:\AI-Office\venv\Scripts\python.exe' 'C:\AI-Office\app\deploy\windows\run_instance.py' --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json'
& 'C:\AI-Office\tools\caddy-2.11.4\caddy.exe' run --config 'C:\AI-Office\instances\junyu\Caddyfile' --adapter caddyfile
```

**备案、公网接入条件和本地配置全部通过后**，由提升权限的管理员注册两个 Windows 开机计划任务。普通账号无权注册 `AtStartup` 触发器，因此不能直接用普通账号运行注册脚本。修正版通过用户在本机输入的同一份 `PSCredential` 启动非管理员子进程、加载用户配置文件，检查实际 SID 及已有 DPAPI 密钥能否解密；验证通过后才以该普通账号、`Password` 登录和 `Limited` 权限注册，不让 SYSTEM 成为密钥所有者。注册会把 Windows 凭据交给本机任务计划程序保存，执行前需用户明确确认；密码不写入命令、脚本或日志。脚本不立即启动任务，但注册后的下一次系统启动会自动触发，所以前置条件未完成时不要提前注册。[微软任务注册权限说明](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/nf-taskschd-itaskfolder-registertask)

当前冻结安装包中的旧任务脚本不再使用。将修正版 `Register-InstanceTasks.ps1` 连同 `ServiceSetup.Common.ps1`、`Test-ServicePreflight.ps1` 放到 `C:\AI-Office\ops`，核验各文件摘要后执行。新的通用交付构建清单已纳入这两项依赖；这不表示原发布 ZIP 已更新。

```powershell
& 'C:\AI-Office\ops\Register-InstanceTasks.ps1' -Config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json' -Python 'C:\AI-Office\venv\Scripts\python.exe' -Caddy 'C:\AI-Office\tools\caddy-2.11.4\caddy.exe' -InstanceName 'junyu'
# 停止前台测试进程后，才手动启动这两个明确名称的计划任务：
Start-ScheduledTask -TaskName 'AI-Office-junyu-Backend'
Start-ScheduledTask -TaskName 'AI-Office-junyu-HTTPS'
```

任务计划设置为启动触发、异常后每分钟重试、允许持续运行，防止同名任务并发。不自动覆盖已有任务，也不替用户结束未知进程。必须在真实服务器完成一次重启后验收，检查两个任务和 HTTPS 实际恢复，不能用“注册成功”代替可用性证据。计划任务是本次实现；无需另装 WinSW 或同时创建同一程序的 Windows 服务。

## 隔离验证与正式验收

部署工具的单元与反代测试：

```powershell
$env:CADDY_EXE = 'C:\AI-Office\tools\caddy-2.11.4\caddy.exe'
& 'C:\AI-Office\venv\Scripts\python.exe' -m unittest discover -s deploy/windows -p test_deployment.py -v
```

测试只创建临时空实例和虚构后端，在随机回环 HTTP 端口实测 Caddy 路径、方法、头部剥离和 413；生产配置另做 validate，不监听 80/443、不申请证书。未设置 CADDY_EXE 时反代实测会明确 skip，不能称为已经执行。

真正 DNS/HTTPS 上线后，可以从独立网络运行无凭据边界探测：

```powershell
& 'C:\AI-Office\venv\Scripts\python.exe' deploy/windows/probe_https.py --domain api.xianxiao.wang
```

探测检查正式证书和 11 个拒绝/未登录入口，不绕过 TLS，不发送真实微信 code、邀请、令牌或业务修改。通过后仍需老板真实微信登录、绑定、交办、读取、验收、登出及 iOS/Android 网络切换正向验收。目前没有公网部署和真机证据，不能把隔离测试等同已上线。

代理不写 HTTP 访问日志，也不持久记录含请求 URL 的 HTTP 错误日志，避免 code/token/敏感查询串落盘。不要开启 debug、log_credentials 或全量请求抓包。业务操作审计留在应用数据库；运维使用计划任务状态、无凭据 HTTPS 探测、证书到期与磁盘监控。维护人仍需建立告警和备份恢复安排，这些未由脚本自动开通。

## 发布前必须验证的反例

| 测试 | 期望结果 |
|---|---|
| 公网访问 `/`、`/office3d.html`、`/api/state`、`/api/export` | 代理拒绝；不能泄露桌面工作台、原始资料或数据库导出 |
| 公网请求开发 `/api/mobile/v1/auth/pair`，包括伪造回环代理头 | 拒绝；不会生成会话 |
| 微信登录成功但未绑定企业用户、无有效邀请 | 不授予企业访问权限 |
| viewer 提交交办、审批或成果验收 | 按角色拒绝 |
| 过期、撤销、伪造令牌访问业务或文件 | 拒绝，客户端回到登录提示 |
| 重复任务提交、超时后重试、审批旧结果版本 | 不重复执行；过期审批返回冲突并要求重新读取 |
| 请求其他企业、客户、文件 ID 或路径穿越 | 拒绝，不返回存在性以外的敏感信息 |
| 手机切换后台、弱网、服务重启 | 显示真实等待/错误，可安全重试，不展示伪成功 |
| 在空目录恢复备份 | 可读到授权备份业务；模型密钥不随普通业务备份传播 |

必须同时留有正向证据：合法老板能够登录、交办、看到实际执行、读取成果、验收并退出。安全拒绝用例通过不代表业务可用。

## 后续规模化前置工作

第二阶段再评估独立企业托管产品与共享 SaaS 的成本。共享 SaaS 至少需要独立租户身份与存储隔离、细粒度权限、配额/计费、加密与密钥管理、迁移删除、监控和支持流程；这些不能由前端“切换企业”按钮代替。

本阶段准备结果可用于账号接入和首家试点，不能向客户承诺已经 24 小时稳定托管、可无限自动调用模型或已通过微信审核。平台要求与工具路径见 [微信接入说明](WECHAT_SETUP.md)。
