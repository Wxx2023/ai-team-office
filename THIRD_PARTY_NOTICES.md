# 第三方组件与素材

本文件记录项目中的第三方来源与待核事项；不替代各组件的原始许可文本，也不对未核验素材授予商业再分发权。

| 组件 | 项目位置 / 获取方式 | 当前处理 |
|---|---|---|
| Three.js r160 及附属加载、控制、导出工具 | `dist/3d/vendor/` | MIT；完整许可见 `LICENSE-threejs.txt`；新增 FBXLoader、GLTFExporter 及其辅助文件均取自 Three.js 官方 r160 |
| fflate 0.6.9 | `dist/3d/vendor/fflate.module.js` | Three.js r160 附带的 FBX 解压依赖，MIT；完整许可见 `LICENSE-fflate.txt` |
| Microsoft Rocketbox 商务男女角色 | `dist/3d/models/humans/` | 微软原仓库 MIT，保留 `LICENSE-Microsoft-Rocketbox.txt`；原始来源、固定提交、纹理转换与哈希见 `SOURCE.json`；GLB 与原创步行动画由 `build_human_assets.cjs` 转换，记录见 `GENERATED.json` |
| Xbot 人形模型（旧素材，当前场景不再加载） | `dist/3d/models/Xbot.glb` | 保留于私有研发仓库；来源与商业再分发许可尚待核验，标准商业试点 ZIP 排除此素材和原始 FBX；已记录许可的 Rocketbox 运行模型及纹理正常交付 |
| openpyxl、pypdfium2 | `requirements.txt`，由 pip 安装 | 指定版本；安装包附带的版权和许可声明仍然适用 |
| Playwright | 可选开发依赖 `package.json` | 只用于开发验证，不随标准试点 ZIP 打包 |
| Phosphor Icons | `dist/workspace-icons/` 与 `miniprogram/assets/phosphor/` | 官方开源图标，MIT；桌面保留 LICENSE.txt 与各文件哈希，小程序保留 license.json；图标在本地加载，无第三方 CDN 请求 |
| 幕僚长虚拟形象 | `dist/workspace-chief.png` | 本项目用图像生成工具制作的虚构角色，仅用于 AI 助手界面；界面明确标注“AI 虚拟形象”，不作为真实客户、员工或视频通话的凭据 |
| Codex、DeepSeek、Ollama/模型权重 | 用户另行安装或提供账号 | 不附带凭据、服务订阅或模型权重；使用条件以对应供应商及模型许可为准 |

公开资料检索保留来源信息及摘要范围。资料进入知识库不等于取得再分发全文、图片或论文的授权。

Rocketbox 固定来源： https://github.com/microsoft/Microsoft-Rocketbox/tree/0943055db6ec570bcef9f2c8b41c9e5467c808f9 。当前场景中的两种商务人物是通用三维虚拟角色，不对应公司员工的个人肖像。标准包仅纳入记录中的两个 GLB、六张同源纹理和运行脚本，逐个核对构建哈希；原始微软许可、来源和转换记录随包保留。未核素材仍不纳入交付。可通过 `--without-3d` 选择纯列表版本。
