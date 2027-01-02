# 第 11 站上行原生调用

仅用于开发版与当前项目的 Skyreach 主会话。普通 Codex 的 `workflow.py submit --mode upper` 仍按本轮计划绑定 guard 和监测。原生入口直接调度固定的宿主任务，复用同一个 workflow、guard、上行脚本、焦点监测和已安装的轨外插件。禁止传入路径或代码。

## 接入条件

- 标准 ok-script 3.0.34 不含回调。开发版需要带应用注册回调的 ok-script，以及宿主 `src.config:config` 的开发版配置。服务启动时由 `OK.start_mcp_server` 调用 `LocalMcpServer.start`、`create_mcp_app` 和 `src.tasks.upper11_bridge.register_tools`。没有公钥信任配置就不挂载。不得通过模型参数选择插件、签名器或 Skill 文件。
- 部署者须先独立审查两套 Skill 及其链接目标、主机入口和受保护的签名环境。核验器使用现有的 Python cryptography 库。Windows 客户端使用预置的非导出 TPM P-256 签名密钥 `Skyreach.Upper11.v1`。64 位 HKLM 的 `SOFTWARE\Skyreach\Upper11` 需要可信部署者固定实际项目目录 `Project` 及 DER SubjectPublicKeyInfo 公钥 `PublicKey`（REG_BINARY）。只信任公钥来自受控签名器的安装。必须隔离密钥使用权，单凭不可导出无法防止同账号其他进程调用签名器。若无法保证签名者身份、文件完整性和目标窗口授权，保持未配置。测试密钥不得用于部署。
- 签名限定主会话标识摘要、HTTP 会话、请求 ID、项目、服务 PID 及启动时间、工具和精确计划。服务只接受 15 秒内的签名，调度锁内核销单次计划，宿主准入窗口仍为 30 秒。计划涵盖目标 PID、最新运行、版本、来源和头像等信息。原生发现、连接、身份确认、工具调用和必要的桌面授权分别保留。

## 单次交接

1. 在授权范围内核实同实例、独占、原始编队、站点进度和恢复条件。先查既有请求或运行，冲突停查。主会话按原生工具说明检查当前连接和工具 schema。只读 `skyreach-upper` 继续可用，不能自行提交。
2. 需要直接取得当前计划时，以空对象调用 `inspect_upper11`。它不取帧、不投递。核对项目、游戏和服务身份、最新记录、插件哈希及四槽来源。只有允许取帧、游戏输入及本次站内套队时才能继续。
3. 原生 `mcp_call` 选择 `submit_upper11`，输入仅为本轮返回的 `diagnostic_id`。由本人核准限时第 11 站上行、预设 2、零／九原／浔／娜娜莉、external:zjhn11/ 1.0.0 一次，转下行即退站。套队可能影响下行同名角色。不连站、重置、领奖或消费。不重复询问已明确的同一业务决定。
4. 拒绝或超时停止。提交回执不明只核对原请求和记录。已取得 `run_id` 时按该 ID 调用 `get_run_status`，核对实际插件、四人动作、上行结果、退站、空闲、队伍和配置。入队不能证明开战。撤回接入须在确认无在途任务后由部署者移除本功能的信任配置，恢复原客户端与宿主依赖并重新核实发现结果。

## 隔离联调

使用隔离 Skyreach 源码目录中的 `tests/Upper11Wire` 编译客户端。测试只使用合成会话和临时签名密钥，链接真实 MCP 连接、传输、目标选择及监听归属代码，替代审批窗口和持久化外壳。编译命令为 `dotnet build tests/Upper11Wire --source <本地包缓存> -p:NuGetAudit=false`。不依赖日用应用启动。

从宿主源目录使用其虚拟环境，临时将带回调的 ok-script 源码、宿主目录和本 Skill 的 tests、scripts 放入进程 PYTHONPATH。使用 `python -B -X utf8 tests/upper11_wire.py <测试客户端 Upper11Wire.dll>`，脚本路径相对本 Skill。依赖同版本的跨仓测试 fixture 和本机审核过的插件文件。仅使用临时目录、独立回环端口、模拟设备与队列，真实运行器返回唯一 ID。首次选站前故意抛出 `fixture stopped before device input`，预期状态为 failed，且须从相同 ID 续查。此项验收到插件调用边界为止。
