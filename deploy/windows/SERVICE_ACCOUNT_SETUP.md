# Junyu Windows 专用账户配置

此流程只适用于已安装的 Windows 主机：源码 `C:\AI-Office\app`，Python 3.13.15 基础运行时 `C:\AI-Office\Python31315`，venv `C:\AI-Office\venv`，实例 `C:\AI-Office\instances\junyu`。现有实例不要再次执行 Bootstrap 或 prepare。

## 1. 用户亲自创建 Windows 账户

在服务器“计算机管理 → 本地用户和组 → 用户”创建启用的本地 `AIOfficeSvc`，由用户亲自输入密码；它不能属于 Administrators。不要添加 Remote Desktop Users、远程管理组或更改登录权利。密码、AppSecret、模型密钥都不进入聊天、脚本、命令参数或上传包。

将本次审阅的 `ServiceSetup.Common.ps1`、`Set-ServiceAccountAccess.ps1`、`Start-LocalSetup.ps1`、`Test-ServicePreflight.ps1` 和修正的 `Register-InstanceTasks.ps1` 作为独立辅助文件放到 `C:\AI-Office\ops`。首次建立 ops 和复制由服务器管理员进行。保留已安装 `app` 的冻结源码及原 release-manifest；不覆盖其旧部署脚本。辅助脚本显式调用 `C:\AI-Office\app\deploy\windows` 内原来的 Python 模块，不能把 Python 模块复制到 ops，因为这会改变其 SOURCE 推导。后续正式 release 再整合通用的任务注册修复；固定 Junyu/域名的这组 ops 配置不是通用企业部署模板。

## 2. 审阅并应用精确目录权限

管理员在服务器的 **64 位、以管理员身份运行的 Windows PowerShell** 执行只读预检：

```powershell
& 'C:\AI-Office\ops\Set-ServiceAccountAccess.ps1'
```

脚本只接受既存启用且非管理员的 `AIOfficeSvc`；遍历所有将显式改 ACL 的目标，拒绝祖先或后代的 junction、符号链接、reparse point，以及可能同时指向目录外文件的硬链接。venv 的基础运行时必须是上述已审阅路径；如实际不同应人工核查原因，不能扩展 `C:\Users` 权限来迁就。

| 显式路径范围 | AIOfficeSvc 权限 |
| --- | --- |
| `C:\AI-Office` 本身 | Traverse 与 ReadAttributes，不允许列目录，不向子项继承 |
| `C:\AI-Office\instances` 本身 | Traverse 与 ReadAttributes，不允许列目录，不向子项继承 |
| `app`、`venv`、`Python31315`、`tools`、`ops` 及各自全部现有子项 | ReadAndExecute |
| `instances\junyu` 及全部现有子项 | Modify |

每个显式目标保留 SYSTEM/Administrators FullControl，所有者设为 Administrators，并替换 DACL 为上述确定规则。根目录 SYSTEM/Administrators 的继承可能同时移除其余 `C:\AI-Office` 子目录的旧广泛继承条目；这些其他子项的显式条目不会被逐项重写。此脚本不承诺清理其他子目录原有的显式特殊授权；有此类定制时须先审阅。`C:\Users`、Windows、Program Files 及 `C:\AI-Office` 之外均不会被写入。目录 ACL 会收紧，应用前需认可这张具体表及继承影响。

确认只读输出且授权此范围后，停止该目录下已在运行的应用，再执行：

```powershell
& 'C:\AI-Office\ops\Set-ServiceAccountAccess.ps1' -Apply
```

逐项写入后重新读取核对；重复执行得到相同目标权限。遇到中途错误会停止，已有权限修改不会自动回退为宽松规则；核对原因后重新执行可补齐。此步骤不创建账户，不存密码，不启动服务或任务，不改端口、防火墙、DNS、远程登录及 `C:\Users`。

## 3. 用户交互启动后台，现有浏览器配置

在当前服务器管理员桌面的普通 Windows PowerShell 中运行：

```powershell
& 'C:\AI-Office\ops\Start-LocalSetup.ps1'
```

Windows 原生 `runas /profile` 提示 `AIOfficeSvc` 密码，用户直接输入。脚本不使用 `/savecred`、`/netonly`，不接收或保存密码。新控制台先核验实际 SID、非管理员 token、已加载的用户配置文件与固定实例，然后仅启动 `run_instance.py --setup`。自动 AI 工作线程暂停，监听仅为 `127.0.0.1:8878`。控制台须保持打开。

在**同一台服务器当前已打开的浏览器**访问：

- 企业设置：<http://127.0.0.1:8878/#company>
- 手机接入：<http://127.0.0.1:8878/mobile-access.html>

浏览器继续使用 Administrator 会话是可行的；保存时执行 DPAPI 的是 `AIOfficeSvc` 后台进程，因此凭据仍归该专用 Windows 用户。此流程不为新账户打开 Edge，不依赖它的浏览器首次启动。不要在自己电脑或手机浏览器使用这些 loopback 地址。

企业初始化需要既存资料根目录和新的/空的业务台账目录。启动器会在服务身份下建立缺失的两个兄弟目录，已存在时保留内容，不清空或覆盖：

- 公司资料目录：`C:\AI-Office\instances\junyu\company-documents`
- 业务台账目录：`C:\AI-Office\instances\junyu\business-ledger`

在界面分别填写它们；都位于本公司授权可写范围，且在源码及 `data` 之外。启动器先实际读取一字节已知源码文件，并在 `data` 下创建、写入、关闭、自动清理唯一小探针，检查真实访问能力；不使用 Windows 上不足以证明 ACL 的 `os.access`。业务台账目录已存在且非空时先核对初始化状态，不删除其内容以绕过检查。完成企业资料、由用户设置应用管理员及启用企业账号模式，再在手机接入页由用户填写 AppID、AppSecret、`https://api.xianxiao.wang`。后台身份和 Windows 账户密码与应用管理员是不同概念。

若 `runas` 报登录类型、Secondary Logon、密码必须更改或配置文件错误，先处理该本地 Windows 错误，不把服务账户升级为管理员、不开放 RDP、不放宽 `C:\Users`。`runas /profile` 使用 Windows 的用户配置文件加载；如果系统策略阻止创建/加载 profile，则停在此处，由服务器管理员检查本地策略、Secondary Logon 与 User Profile Service 的事件。无需为浏览器单独初始化 profile。参考：[Microsoft Run As 说明](https://learn.microsoft.com/en-us/troubleshoot/windows-server/shell-experience/use-run-as-feature)、[Windows 用户配置文件](https://learn.microsoft.com/en-us/windows/win32/shell/about-user-profiles)、[PowerShell LoadUserProfile](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.management/start-process?view=powershell-5.1)。

## 4. 绑定公司与同身份 DPAPI 检查

完成配置后，在后台控制台按 Ctrl+C，再在仍属于 `AIOfficeSvc` 的同一窗口执行：

```powershell
& 'C:\AI-Office\venv\Scripts\python.exe' -B 'C:\AI-Office\app\deploy\windows\prepare_instance.py' bind-company --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json'
& 'C:\AI-Office\venv\Scripts\python.exe' -B 'C:\AI-Office\app\deploy\windows\prepare_instance.py' check --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json'
& 'C:\AI-Office\venv\Scripts\python.exe' -B 'C:\AI-Office\app\deploy\windows\run_instance.py' --config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json' --check
```

`bind-company` 只对尚未绑定实例执行一次；已绑定时只运行两个 check，不解除绑定。`run_instance.py --check` 校验公司/企业账户/域名并以当前用户解密已设置的微信凭据，不启动监听或自动工作。它验证本地可解密，不代表微信授权有效，也不代表网络或公网已经上线。

## 5. 上线条件全部满足后才注册开机任务

**任务即使本次没有 Start，也会在下一次系统重启时启动。** 因此只有 DNS、适用的备案/公网启用条件、证书/网络准备及用户明确同意 Windows Task Scheduler 保存该账号凭据等前置条件全部满足后，才可另行批准注册。任何前置条件未完成时都停留在本机配置，不能预先注册为“待办”。本次 ops 配置步骤本身不注册任务。

Windows 明确限制普通用户注册 BootTrigger；任务注册必须在提升的管理员控制台执行。修正的 ops 版本会用用户在 `Get-Credential` 窗口输入的同一个 PSCredential，经 Windows `Start-Process -Credential -LoadUserProfile` 启动隐藏预检子进程。子进程首先校验实际 token SID 等于 `AIOfficeSvc` SID、非管理员 token、已加载 profile，再执行公司配置检查、同身份 DPAPI 解密检查和 Caddy 校验。子进程成功退出后，管理员才用同一个凭据为这个用户注册 Password/Limited 任务；管理员本人的 DPAPI 检查不能代替它。参考：[Microsoft BootTrigger 权限限制](https://learn.microsoft.com/en-us/windows/win32/taskschd/boottrigger)。

在所有上线门槛与保存凭据确认通过后，管理员可另行执行：

```powershell
& 'C:\AI-Office\ops\Register-InstanceTasks.ps1' -Config 'C:\AI-Office\instances\junyu\.ai-office-hosted-instance.json' -Python 'C:\AI-Office\venv\Scripts\python.exe' -Caddy 'C:\AI-Office\tools\caddy-2.11.4\caddy.exe' -InstanceName junyu
```

默认源码模块目录仍是 `C:\AI-Office\app\deploy\windows`。脚本不更改执行策略，不授予本地管理员权限，不自动授予“作为批处理作业登录”，不修改任务目录 ACL 或远程登录设置。每项注册后重新读取实际 principal SID、Password 登录类型、Limited 运行级别及唯一动作的执行路径、参数、工作目录；任一不符即失败。不能改为 S4U 来规避密码。现场还须核验有效的 Log on as a batch job / Deny log on as a batch job 策略及任务运行结果；注册成功本身不能证明后续登录成功。若中途失败，脚本只回滚本次已确认新建、且唯一标记仍匹配的任务；不删除预先存在或标记已变化的任务。若回滚失败会列出必须在重启前人工处理的任务名；不要直接重试或重启。参考：[Microsoft 任务注册与批处理登录要求](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/nf-taskschd-itaskfolder-registertask)。

凭据仅传给 Windows 的进程创建和任务注册 API，不出现在子进程命令行、日志或文件。Windows Task Scheduler 将保存任务凭据，必须获得用户明确同意。常规维护应由用户使用旧密码正常更改密码，然后更新任务保存的密码并重做 DPAPI 检查；不要用管理员重置密码代替正常更改，以免失去旧 DPAPI 数据访问。

本文件描述可审阅的下一步流程；只有在实际服务器执行并检查成功后才能记录为已完成。
