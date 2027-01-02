# 写第一份外置轮转

只写轴时，交付一个独立的工坊 ZIP。准备上传时看[工坊投稿](#工坊投稿)，已有包可直接看[审包与迁移](#审包与迁移)。修改宿主源码时另按[贡献流程](SKILL.md#ok-nte-源码贡献)核对目标版本。

## 先验随附模板

在 `skills/ok-nte-rotation-authoring` 目录用 Python 3.12 运行。以下离线步骤只用标准库，不加载 ok-nte 或包内代码。

```powershell
python -B scripts/validate_package.py assets --check-hooks
```

看到 `OK` 后，对照这两个文件读一次普通回合。

| 文件 | 先看哪里 | 改成自己的轴时 |
| --- | --- | --- |
| [team.json](assets/team.json) | `slots[0]` 用 `index: 0` 指向第一位，`kind` 为 `external` | 填作者、名称、版本和实际槽序。`file` 对应源码文件名，`class_name` 对应顶层类名 |
| [rotation_template.py](assets/rotation_template.py) | `ExampleRotation` 继承 `BaseChar`，在 `combat_plan()` 注册 Q 和 E，把普通入口交给 `perform_entry` | 在 `describe_role()` 描述定位，在入口写动作顺序和失败分支。注册本身不发键 |

模板先尝试 Q（极轨终结）。成功后普攻 0.8 秒并返回，只有 Q 返回假值才试 E（变轨技能）。`max_field_time=1.5` 控制的是普攻兜底预算。默认弧盘、路线和切人还要看[宿主调度](references/api_reference.md#队伍加载与战斗入口)。模板演示接口，未针对具体角色验证。

## 从模板到 ZIP

在同一个 PowerShell 窗口分两步执行。第一步在系统临时目录下建独立副本，保留原模板。要长期保存时把 `$work` 换成仓库和自动加载目录之外的新路径。

```powershell
$work = Join-Path $env:TEMP ('nte-rotation-' + [guid]::NewGuid().ToString('N'))
$PackageDir = Join-Path $work 'package'
$PackageZip = Join-Path $work 'rotation.zip'
New-Item -ItemType Directory -Path $PackageDir -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath 'assets/team.json','assets/rotation_template.py' -Destination $PackageDir -ErrorAction Stop
$PackageDir
```

在 `$PackageDir` 中修改清单和角色源码。第一次演练可以原样打包。第二步先检查目录，只把文件放进 ZIP 根层，最后逐字节比对。

```powershell
python -B scripts/validate_package.py $PackageDir --check-hooks
if ($LASTEXITCODE -ne 0) { throw '请先修正包目录' }
$files = (Get-ChildItem -LiteralPath $PackageDir -File).FullName
Compress-Archive -LiteralPath $files -DestinationPath $PackageZip -ErrorAction Stop
python -B scripts/validate_package.py $PackageZip --against $PackageDir --check-hooks --json
if ($LASTEXITCODE -ne 0) { throw '请核对归档内容' }
$PackageZip
```

最后看 `ok` 和 `version`。`--against` 比较清单和每份源码的原始字节，换行变化也会失败。重复演练请换新输出路径。

### 验包失败时

| 报错或现象 | 检查位置 |
| --- | --- |
| `expected flat root files`、`missing team.json` | 打开 ZIP 应直接看到 `team.json`，不要连同外层目录打包 |
| `missing or unexpected files` | 实际文件必须和声明完全一致。移走缓存、辅助文件、旧 ZIP |
| `invalid Planner hook`、`incompatible` | 核对[四个 hook](references/api_reference.md#四个-hook-的当前签名)、工厂构造参数、`perform` 和直接绑定的 `entry` |
| `package contents differ` | 确认校验的是同一份源码目录和本次归档 |

[校验器](scripts/validate_package.py)检查扁平结构、文件大小、清单、源码编译和顶层类。加 `--check-hooks` 才检查直接定义的方法签名。退出码 0 为通过，1 为校验失败，2 为命令参数错误。完整限制与[运行时注册要求](references/api_reference.md#工坊外置包)分开核对。静态通过不能证明继承关系、动作结果、可安装性或代码安全。

## 工坊投稿

已有可信 ZIP 或扁平源码目录时，直接从这里开始。在本技能目录用 Python 3.12 运行[发布准备工具](scripts/prepare_workshop.py)。它默认只预览，不执行角色代码、不连接游戏、不上传。

### 选对改名方式

| 目标 | 参数 | 工坊结果 |
| --- | --- | --- |
| 测试包首次公开 | `--author` 和 `--name` | 用已确认的作者和易识别的阵容、打法命名，如“零九浔娜·创生回放轴”。去掉本地队号和测试后缀 |
| 更新已发布的轴 | 保留作者和名称，指定 `--version 1.0.1` | 在同一组保留历史版本。改名或换作者会改变归组 |
| 另一种打法 | 用新的 `--name`，必要时加 `--filename` | 同阵容可分组。只改 ZIP 文件名不能消除同作者、名称、版本冲突 |
| 清理槽位昵称 | 每个已占槽位各传一个 `--display '中文=English'` | 按 `index` 从小到大更新展示名，保留槽序、文件、类和实现标识 |

### 预览并生成投稿文件

以下命令用随附模板离线演练。正式投稿把 `$source` 换成实测 ZIP，填写公开作者、名称和说明。说明写清槽序、动作、适用场景与限制。实测要分清 HUD 倒计时和实际耗时，写明样本数。去掉本机路径、凭据、日志和私人配置。

```powershell
$source = 'assets'
$work = Join-Path $env:TEMP ('workshop-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null
$desc = Join-Path $work 'public.txt'
'单角色模板，仅演示接口，未实测。' | Set-Content -LiteralPath $desc -Encoding UTF8
$display = @('--display', '演示=Example')
$release = @($source, '--author', 'Example', '--name', '单角色演示轴',
             '--description-file', $desc) + $display
$preview = python -B scripts/prepare_workshop.py @release | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw $preview.error }
$preview | Select-Object original,group_changed,catalog,archive,sha256
$preview.pr_body
```

- 四人包示例。若实际槽序为零、九原、浔、娜娜莉，将上面的 `$display` 赋值换成 `$display = @('--display','零=Zero','--display','九原=Jiuyuan','--display','浔=Hotori','--display','娜娜莉=Nanally')`。
- `group_changed` 比较输入包和发布包的归组。正式发布时令 `$catalog` 指向最新工坊 `teams.json`，在预览前执行 `$release += @('--catalog', $catalog)`。`catalog=unchecked` 表示没有比对，`existing_group` 表示同组已有其他版本，`new_group` 表示快照中没有此组。另查待合并 PR。
- 包内描述和 `pr.md` 默认补齐[写轴 Skill](https://github.com/os233/ok-nte-rotation-skills/blob/main/skills/ok-nte-rotation-authoring/SKILL.md)与[工具教程](https://github.com/os233/ok-nte-rotation-skills)。已有链接不重复追加。`--no-links` 只关闭自动追加。说明连链接最多 2,000 字，超长需自行精简。

核对预览后，在同一窗口继续。输出目录必须是新路径，且位于源码目录之外。

```powershell
$out = Join-Path $work 'release'
$staged = python -B scripts/prepare_workshop.py @release --out $out | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw $staged.error }
$zip = Join-Path $out $staged.archive
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $preview.sha256) { throw '预览与成品不同' }
python -B scripts/validate_package.py $zip --check-hooks --json
if ($LASTEXITCODE -ne 0) { throw '验包失败' }
Get-Content -LiteralPath (Join-Path $out 'pr.md') -Encoding UTF8
```

### 从本地成品到上架

1. 工具保留源码原始字节，只重写 `team.json`，并回读 ZIP。元数据变更后，旧包与新包的整包哈希会不同。`--against` 用于同一版成品与对应发布目录，不能直接比较改名前后的清单。
2. 在[工坊仓库](https://github.com/BnanZ0/ok-nte-char-code)最新 `main` 的独立工作区，仅加入 `codes/` 下的新 ZIP。运行 `python -B scripts/build_catalog.py --check`，确认退出码 0。保留旧版，不提交 `teams.json`、`pr.md`、截图或本地测试记录。
3. 仅在用户明确授权本次投稿后，用 `pr.md` 作正文，向工坊 `main` 提 PR。回读文件列表和 ZIP 哈希，核对链接、目标分支和目录构建。若回执不明，先查原分支和已有 PR。
4. 分开记录投稿链接、检查、合并与客户端索引。构建成功仍可能在等待审核或镜像更新。

## 审包与迁移

已有 ZIP 时，把 `$PackageZip` 设为其路径。先验结构，再用[分类器](scripts/classify_plan.py)找需要人工审阅的代码。对陌生包只读源码，尤其检查模块顶层副作用、文件和网络操作，不导入、不安装、不执行。

```powershell
python -B scripts/validate_package.py $PackageZip --check-hooks --json
python -B scripts/classify_plan.py $PackageZip --json
```

- **输入不同。** 已解压的单个包目录交给校验器。分类器接受一个或多个 ZIP，传目录时只找顶层 `*.zip`，不递归。
- **标记可以并存。** `new_api` / `legacy_api` 提示新旧接口，`internal_access` 提示内部调用或导入，`fixed_axis` 提示固定轴特征。按[迁移对照](references/legacy-and-fixed-axis.md)逐项复核，改后重新验目录和 ZIP。
- **读出不等于合规。** `manifest_status` 只说明清单对象是否可读（`ok`、`missing`、`invalid`）。`decode_errors` 列出解码失败项。`parse_error` 表示语法错误后退回文本扫描，可能误报。分类退出码 0 为全部读出，1 为无成功项，2 为参数错误，3 为部分失败。

## 继续写整队

先按[学习路线](references/learning-map.md)读单角色，再用[合轴清单](references/synergy-checklist.md)核对保留、路线、窗口与超时。只有队号时先查[队伍卡](../ok-nte-rotation-library/SKILL.md)。公开资料可按[调研清单](references/research-sources.md)查工坊与攻略，或[查角色技能](references/skill-lookup.md)，这两项在线查询需要网络。

交付时说明宿主接口假设、槽序、动作、失败出口和未测项。验包后若获实机授权，再按[测轴流程](../ok-nte-rotation-benchmark/README.md)核对实际加载的包及基线。独立测试可在本技能目录运行 `python -B -m unittest discover -s tests -v`，下载器测试使用模拟响应。
