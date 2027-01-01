# 写轴前调研

离线审查先读已有工坊包、截图和档案。需要新截图时，获准后用 [ok-nte-inspect-loadout](../../ok-nte-inspect-loadout/SKILL.md) 采集当前队伍配装截图，逐槽读图核对弧盘被动、R 冷却、空幕卡带 Buff 与觉醒，再与公开资料对照。

只检索公开可见内容。遇到登录墙、验证码或反爬校验立即停止访问该来源，不绕过限制。记录缺项、版本冲突和无法访问的页面。Wiki 和社区教程中的数值、时长、键位及连招结论一律标为 `UNVERIFIED`，多篇一致也不能直接作为默认值。

## 1. 先找同角色和同配队的工坊轴

先查 [ok-nte-char-code](https://github.com/BnanZ0/ok-nte-char-code)，再按宿主配置检查已安装的工坊目录和下载缓存（若存在）。用角色中英文名、队友组合和包名交叉搜索，对照清单的槽位与版本。路径无命中时去掉筛选再查。

以下命令需要联网。请在写轴技能目录运行 [fetch_workshop_refs.py](../scripts/fetch_workshop_refs.py)。先列出，再将匹配项下载到宿主、自动加载目录和 Python 搜索路径之外的新目录。以下示例假设临时目录下的目标尚不存在。

```powershell
python -B scripts/fetch_workshop_refs.py --list --query Zero
python -B scripts/fetch_workshop_refs.py --query Zero --dest "$env:TEMP/workshop-zero"
```

- 默认 `--repo BnanZ0/ok-nte-char-code --ref main`，可指定提交 SHA 复现。按 ZIP 或 `team.json` 路径忽略大小写匹配子串，不检索文件内容。目录以斜线结尾。省略筛选会选中全部候选。
- 优先使用环境变量 `GITHUB_TOKEN`，避免 `--token` 出现在命令历史或进程参数中。脚本仅在请求头发送令牌，拒绝重定向。每次请求超时设置为 15 秒，文件树上限 8 MiB，最多 100 个文件、合计 16 MiB。单个 ZIP、清单、源码分别限制为 2 MiB、64 KiB、512 KiB。
- HTTP 403 可能是限流或权限不足。设置 `GITHUB_TOKEN` 后重试，或改查本地镜像、缓存或已下载的 ZIP。
- 只保存原始 ZIP 或目录内的 `team.json` 和其外置槽位声明的同级 Python 文件。文件设为只读，不解压、不覆盖。退出码 0 成功，1 无匹配或获取/写入失败，2 参数错误。写入失败时勿使用残留文件。

**严禁导入、安装或执行未审查的第三方 Python 代码。** 只做静态阅读和以下检查。将 `$PackageZip` 设为实际 ZIP 路径，先用 `python -B scripts/validate_package.py $PackageZip --check-hooks --json` 检查结构与签名，再用 `python -B scripts/classify_plan.py $PackageZip --json` 分类。逐个传入 ZIP，分类器不会递归扫描子目录。散装包直接用校验器检查包目录，人工按下表审阅源码。下载器会省略未声明文件，子集通过校验不能证明原目录合规。

| 标记 | 如何取舍 |
| --- | --- |
| `new_api` | 核对实际签名、顶层副作用、文件和网络访问后借鉴动作拆分 |
| `legacy_api` | 提取行为意图，按[迁移对照](legacy-and-fixed-axis.md)用无参接口重写 |
| `internal_access` | 记录版本依赖，用公开接口替代私有读写 |
| `fixed_axis` | 仅提取顺序和失败条件，优先改用路线和窗口 |

逐项检查全部标记，它们可同时出现。解析失败或缺少源码时保留疑点。静态通过不代表安全或运行时兼容。

## 2. 异环 Wiki 与攻略站汇总

| 来源 | 链接 | 适用内容 |
| --- | --- | --- |
| 异环信息站 | [ntestation.com](https://www.ntestation.com/) | 角色机制、技能倍率、觉醒、战斗系统 |
| 渡鸦攻略站 | [mygamewiki.com](https://mygamewiki.com/) | 配队推荐、输出手法、环合图鉴、配队工具 |
| Prydwen | [prydwen.gg](https://www.prydwen.gg/neverness-to-everness) | 英文评测、配装、循环、伤害计算 |
| 环世全鉴 | [wiki.mysqil.com](https://wiki.mysqil.com/) | 中文角色攻略、DPS 计算、养成规划 |
| 哔哩哔哩 BWIKI | [wiki.biligame.com/yh](https://wiki.biligame.com/yh/首页) | 综合百科、角色图鉴、玩法 |

### 官方资讯与社区攻略

| 来源 | 链接 | 适用内容 |
| --- | --- | --- |
| 异环官网 | [yh.wanmei.com](https://yh.wanmei.com/main.html?nav=5) | 版本公告、更新说明 |
| 塔吉多官方社区 | [tajiduo.com](https://www.tajiduo.com/bbs/index.html) | 官方资讯及玩家攻略 |
| TapTap 异环攻略区 | [taptap.cn](https://www.taptap.cn/app/714119/topic?type=strategy) | 图文攻略、配队、手法 |

### 自动轴开发参考优先级

1. 角色机制与数值优先查异环信息站，用环世全鉴交叉核对。
2. 配队与输出轴优先查渡鸦攻略站、Prydwen、环世全鉴。
3. 实战手法参考塔吉多、TapTap 和 B 站实战视频，再按第 4 节用游戏实测验证。

社区 Wiki 属于非官方资料，核对版本、觉醒和装备，避免照搬旧版本攻略。[Fandom](https://neverness-to-everness.fandom.com/)、[nte.hq1.pro](https://nte.hq1.pro/) 和 [everness.info](https://everness.info/zh-Hans) 保留为补充来源。

### 公开页面抽查（2026-12-23）

下表记录单次样本，不能保证其他页面可读。先确认详情页正文包含目标字段，不能凭 HTTP 200、标题或搜索摘要认定提取成功。普通动态页面可在浏览器渲染后核对。遇到访问限制按本文开头的规则停止，改查其他来源。

| 资料样本 | CodeBuddy WebFetch | 本机未登录 Edge |
| --- | --- | --- |
| 异环信息站 · [早雾](https://www.ntestation.com/早雾) | 可读分段倍率、点按与长按差异、觉醒 | 入口与详情连接中断 |
| 渡鸦 · [Exe 黯星队](https://mygamewiki.com/gallery/team-detail.html?id=team-exe-anxing-yiluo) | 可读队员分工、环合和配装，未确认折叠的技能顺序 | 入口与详情连接中断 |
| Prydwen · [Elyms](https://www.prydwen.gg/neverness-to-everness/characters/elyms) | 可读英文配装、面板建议和分步循环 | 入口返回 403 并要求验证，停止 |
| 环世全鉴 · [卡厄斯](https://wiki.mysqil.com/characters/kaesi) | 可读倍率、觉醒、配队和材料 | 可读技能倍率 |
| BWIKI · [早雾](https://wiki.biligame.com/yh/早雾) | 可读技能描述，部分等级表为空 | 可读终结技和被动描述 |
| 异环官网 · [1.5 公告](https://yh.wanmei.com/news/gamebroad/20261104/264869.html) / [1.6 公告](https://yh.wanmei.com/news/gamebroad/20261216/265608.html) | 可读 1.5 更新及修复项 | 可读 1.6 维护时间和活动说明 |
| 塔吉多 · [活动日历](https://www.tajiduo.com/bbs/index.html#/post?postId=559868&id=2) / [配队讨论](https://www.tajiduo.com/bbs/index.html#/post?postId=566720) | 入口与日历帖仅有页头 | 渲染后可读日历帖和配队帖评论，区分官方正文与玩家建议 |
| TapTap · [残虹手法](https://www.taptap.cn/moment/841806661629772580) | 专题页仅有标题等信息，直达帖子可读首轮动作和切人顺序 | 可读攻略导航和帖子正文 |

缺失的倍率不要当作零，缺失的动作顺序不要从队员排列推断。引用具体数值或手法时，重新查目标版本并记录实装前提。

### 角色机制与配装核查

每个角色按版本、技能等级和命座记录以下项目。

- 技能 CD、冷却起算点、能量消耗及回能条件。
- 增益持续时长、刷新或叠加方式、洞察/领域/反应等触发条件。
- 切入与切出效果、离场后是否保留、改变循环的命座质变点。

**配装 Buff（空幕 / 驱动块 / 弧盘）核查**。先向用户确认或查看游戏内面板，逐角色记录实际穿戴，缺项标为待确认，不默认专武或毕业套。配装效果与时机结论同样标为 `UNVERIFIED`，按第 4 节授权后做单变量实机 A/B 验证。

- 空幕 / 驱动块（卡带）套装：核对触发动作（普攻、重击、E、Q、闪避、切入、属性反应）、持续时长、叠层与刷新规则、内置 CD 及切出后是否保留。
- 弧盘（武器）：分别核对被动与主动技（R）的触发条件、CD 和增益窗口（如扣血增伤、后台加攻），从主 C 爆发命中时刻倒推 R 的释放时机。

## 3. 图文和视频取样

在塔吉多、TapTap、小黑盒（HeyBox）、哔哩哔哩（B站）、抖音、NGA 逐平台替换下列检索词，追加版本、命座或队友名缩小范围。

- `异环 <角色名> 输出手法`
- `异环 <主C> <辅助> 配队 轴 图文攻略`
- `异环 <角色名> 循环 连招 取消后摇`

按图文段落或视频时间戳拆出动作顺序，分开记录点按/长按及松开时机、普攻重置帧、闪避取消信号和爆发窗口交接顺序。剪辑、倍速或不可见按键导致的未知时长留空。将每个候选变量单独写入 `docs/` 或设计说明的假设表。

| 来源、版本、定位 | 阵容与前提 | 候选变量 | 宿主输入核对 | A/B 与判据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| 链接、日期、时间戳 | 主C、辅助、命座、增益已触发 | 闪避取消时机 | 绑定键、按下/释放、焦点模式 | A 原时机 / B 命中后取消，比较漏段和 HUD 耗时 | UNVERIFIED |

## 4. 写前对照，写后实测

写轴前对照游戏说明和目标 [ok-nte](https://github.com/BnanZ0/ok-nte) 的键位配置、输入实现、按下/释放配对与前后台语义。例如后台发送 `WM_RBUTTONDOWN` 并延迟释放未必等价于前台闪避长按。无法确认时保留假设，不照搬键位或时长。

写完且审查通过后，获授权再用 [ok-nte-rotation-benchmark](../../ok-nte-rotation-benchmark/SKILL.md) 做单变量 A/B 实机验证。固定站点、队伍、装备、窗口焦点和声音设置，仅改一个参数。记录两组 run_id、HUD 耗时、动作命中、路线交接与失败样本。只对实测条件另记结论，未测或证据不足继续标 `UNVERIFIED`。
