# KeyTone · Windows 机械键盘音效反馈

在笔记本自带键盘上打字时，实时播放机械键盘风格的敲击声。程序常驻系统托盘，在浏览器、Word、记事本、IDE 等任意前台窗口中都能触发；支持内置音效、自定义 WAV/MP3、音量调节、空格/回车/退格的独立音效、全局静音快捷键和开机自启动。

**GitHub 仓库：** <https://github.com/Zero20230619/keytone>

![KeyTone 设置界面](docs/screenshot.png)

## 1. 方案概览

| 需求 | 实现 |
| --- | --- |
| 全局键盘监听 | `pynput.keyboard.Listener` 低级键盘钩子，监听 keydown，忽略按住产生的系统重复事件 |
| 低延迟播放 | 预解码音频 + 单个常驻 WASAPI 输出流 + NumPy 实时混音；按下按键只做一次入队，不读文件、不起线程 |
| 内置音效 | 4 套 48 kHz/16-bit WAV：清脆青轴、低沉红轴、段落茶轴、复古打字机 |
| 自定义音频 | UI 导入 `.wav/.mp3`，复制到用户音效目录；也支持手动放入目录后刷新 |
| 按键映射 | 空格、回车、退格可分别选择音效，默认“跟随全局” |
| 托盘 | `pystray`，菜单含启用/禁用、选择音效、打开设置、退出；关闭/最小化窗口只隐藏到托盘 |
| 全局快捷键 | `Ctrl+Alt+M` 静音/恢复，不依赖窗口焦点 |
| 开机自启动 | HKCU `Run` 注册表项；带 `--autostart` 启动时静默进入托盘 |
| 打包 | PyInstaller 单文件、无控制台窗口的 `KeyTone.exe` |

### 为什么不用 pygame / playsound

`playsound` 同时播放能力弱且每次播放有额外开销；`pygame.mixer` 可用，但延迟和并发混音的控制不如直接使用 PortAudio/WASAPI。本项目用：

- `sounddevice`：直接访问 Windows WASAPI 默认输出设备；
- `soundfile` + `libsndfile`：WAV/MP3 解码（PyInstaller 会打包对应的 DLL）；
- NumPy：将每套音效预转成当前输出采样率，在音频回调里混合多个“声音实例”，支持快速连打和声音重叠。

### 延迟设计

- 音频流在程序启动时常驻，按下按键不会创建流或加载文件；
- 所有音效在启动/导入时解码、重采样、裁剪首尾静音并归一化；
- 键盘回调里只执行一次字典查找和短锁入队；
- WASAPI 共享模式、512 帧缓冲。实测（Windows 11、44.1 kHz、WASAPI、512 帧）PortAudio 报告的流延迟约 **23 ms**，按键入队约 **10–40 µs**；
- 目标 < 30 ms 在这个配置下达成。实际听感还取决于声卡/蓝牙耳机自身的缓冲，蓝牙设备通常比有线慢。

> 如果系统不支持 44.1/48 kHz 或 WASAPI 打开失败，程序会自动尝试其他采样率、缓冲和 PortAudio 默认输出设备；可在日志里看到最终使用的后端和延迟。

### 资源占用（开发机实测）

| 指标 | 数值 |
| --- | --- |
| 工作集（Task Manager 的“内存”） | 源码约 66 MB；exe 子进程约 72–81 MB + 9 MB 引导进程（合计约 81–90 MB） |
| 私有工作集 | 约 36–38 MB |
| 空闲 CPU | 约 1.8–2.9% 单核（16 线程机器上 Task Manager 显示约 0.1–0.2%） |
| 单文件 exe | 约 33.7 MB |

音频回调本身会每约 11.6 ms 唤醒一次（512 帧 @ 44.1 kHz），因此空闲时不是绝对 0%，但整体对系统影响很小；继续增大缓冲会降低 CPU，却会牺牲按键反馈延迟。

## 2. 项目结构

```text
keytone/
├─ main.py                     # 程序入口：日志、单实例、DPI、启动/异常兜底
├─ keytone/
│  ├─ __init__.py              # 版本号和显示名
│  ├─ app.py                   # 应用编排：状态、持久化、导入、线程/UI 消息队列、退出
│  ├─ audio.py                 # 解码、重采样、低延迟输出流、实时混音引擎
│  ├─ autostart.py             # HKCU Run 注册表读写
│  ├─ config.py                # JSON 配置加载/校验/原子保存
│  ├─ keyboard_listener.py     # 全局键盘钩子、去重、Ctrl+Alt+M 检测
│  ├─ paths.py                 # 源码/打包资源路径、%APPDATA% 数据目录
│  ├─ sound_library.py         # 内置/用户音效发现、命名、导入复制
│  ├─ tray.py                  # 系统托盘图标和菜单
│  ├─ ui.py                    # Tkinter 设置窗口（DPI 自适应、自定义开关）
│  └─ winutil.py               # DPI、单实例互斥量、原生 MessageBox
├─ assets/
│  ├─ icon.ico                 # 应用/exe 图标
│  ├─ icon.png                 # 托盘图标
│  └─ presets/
│     ├─ blue_switch.wav
│     ├─ red_switch.wav
│     ├─ brown_tactile.wav
│     └─ typewriter.wav
├─ tools/
│  ├─ generate_assets.py       # 重新生成合成音效和图标（确定性输出）
│  └─ audio_probe.py           # 音频设备/延迟/试听诊断工具
├─ tests/
│  ├─ test_audio.py
│  ├─ test_config.py
│  ├─ test_keyboard_listener.py
│  └─ test_sound_library.py
├─ docs/
│  └─ screenshot.png
├─ KeyTone.spec                # PyInstaller 单文件打包配置
├─ version_info.txt            # exe 文件版本/产品信息
├─ requirements.txt            # 运行 + 打包依赖
├─ requirements-dev.txt        # 测试依赖
├─ build.ps1 / build.bat       # 一键建 venv、装依赖、生成资源、打包
├─ pytest.ini
├─ .gitignore
└─ README.md
```

### 每个文件做什么

| 文件 | 说明 |
| --- | --- |
| `main.py` | 解析 `--autostart`/`--show`，初始化日志与 DPI，申请单实例互斥量，构造 `KeyToneApp`，把致命错误显示为 Windows 原生对话框 |
| `app.py` | 唯一的状态中心；负责配置加载、音效库刷新、按键音效选择、音量、托盘/UI 间的线程安全消息、自启动、导入和退出清理 |
| `audio.py` | `decode_audio_file()` 完成解码/单声道/重采样/去静音/归一化；`AudioEngine` 负责 WASAPI 流和 `_Voice` 混音 |
| `keyboard_listener.py` | 将 pynput 的按键事件标准化；用按下集合抑制 OS 自动重复；检测 `Ctrl+Alt+M`，触发时不额外播放 `M` |
| `sound_library.py` | 扫描 `assets/presets` 与 `%APPDATA%\KeyTone\sounds`，生成稳定 ID，处理重名导入和显示名 |
| `config.py` | 读取时容错和钳制，损坏文件备份为 `config.broken-*.json`，保存时先写临时文件再原子替换 |
| `autostart.py` | 写入/删除 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\KeyTone`，自动为路径加引号 |
| `tray.py` | 创建托盘图标；菜单在音效列表/启用状态变化后重建；所有动作投递回 Tk 主线程 |
| `ui.py` | 设置窗口、自定义 Canvas 开关、音效下拉框、音量、导入、按键映射、自启动、状态栏；窗口按 DPI 和内容自适应尺寸 |
| `winutil.py` | DPI awareness、单实例 Mutex、无 Tk 时的 MessageBox |
| `tools/generate_assets.py` | 用正弦/噪声/包络/FFT 带通合成 4 套音效，并生成多尺寸 ICO；可重复运行 |
| `KeyTone.spec` | 打入 `assets`，使用窗口模式、图标、版本资源；依赖 hook 自动收集 PortAudio/libsndfile DLL |

## 3. 环境要求

- Windows 10 / 11（64 位）
- Python 3.10+（本项目在 Python 3.15.0 上开发、打包和验证）
- 可用的扬声器/耳机输出设备
- 仅源码运行不需要管理员权限；开机自启动写入当前用户 HKCU，也不需要管理员

## 4. 从源码运行

先克隆公开仓库（或解压下载的源码包），在 PowerShell 中进入项目目录：

```powershell
git clone https://github.com/Zero20230619/keytone.git
cd keytone

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

python main.py
```

如果 PowerShell 提示禁止运行脚本，可以不激活虚拟环境，直接用：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

也可以直接使用 `build.ps1` 自动创建 `.venv` 并安装依赖（它同时会打包）。

### 首次启动

1. 程序显示设置窗口；
2. 在任意窗口中打字即可听到当前音效；
3. 点右上角关闭或最小化按钮，窗口隐藏到系统托盘，后台继续工作；
4. 双击托盘图标可重新打开设置；
5. 托盘右键菜单可以切换启用状态、选择音效、打开设置或退出。

## 5. 使用说明

### 5.1 选择音效与试听

- “当前音效”下拉框内置：
  - 清脆青轴（`blue_switch.wav`）
  - 低沉红轴（`red_switch.wav`）
  - 段落茶轴（`brown_tactile.wav`）
  - 复古打字机（`typewriter.wav`）
- 选择后下一次按键立即使用新音效，不需要重启；
- “试听”按钮可在不按键的情况下播放当前音效；
- “音量”滑块即时生效，设置会在约 300 ms 后自动保存。

### 5.2 导入自定义音频

点击“导入音频…” → 选择 `.wav` 或 `.mp3`。导入成功后：

1. 文件被复制到 `%APPDATA%\KeyTone\sounds\`；
2. 自动加入下拉框，显示为“自定义 · 文件名”；
3. 自动选中并试听；
4. 下一次按键生效。

限制与处理：

- 支持 `.wav` / `.mp3`，单文件 ≤ 30 MB；
- 时长 ≤ 15 秒（机械键盘敲击音通常 0.05–0.5 秒即可）；
- 程序会自动混合为单声道、重采样到当前输出采样率、裁剪首尾静音并归一化音量；
- 如果 MP3 解码失败，用音频工具另存为 PCM WAV 后重试。

### 5.3 空格 / 回车 / 退格的独立音效

在“按键独立音效（可选）”里：

- 默认全部“跟随全局”；
- 可以将空格设为更闷的低沉音效、回车设为打字机音效、退格设为短促的清脆音效；
- 选择立即保存；清回“跟随全局”即可恢复统一音效。

### 5.4 全局静音快捷键

`Ctrl+Alt+M` 在任意窗口下切换静音/恢复：

- 静音时只停止按键音效，程序仍在后台监听；
- 再次按下恢复；
- 设置窗口右上角的“已启用/已静音”和托盘菜单会同步更新；
- 该组合键由低级键盘钩子识别，不会占用/屏蔽系统的其他按键。

> 如果与其他软件冲突，可修改 `keytone/keyboard_listener.py` 中的 `HOTKEY_DISPLAY` 文案和 `_handle_press` 中的组合逻辑，然后重新打包。

### 5.5 开机自启动

勾选“开机时自动启动”后，会在：

```text
HKCU\Software\Microsoft\Windows\CurrentVersion\Run
```

写入名为 `KeyTone` 的字符串。登录时以 `--autostart` 启动，不显示主窗口，直接进入托盘。

注意事项：

- 这是当前用户级启动项，无需管理员权限；
- 如果你移动了源码目录或 `KeyTone.exe`，启动项路径会失效。请取消再重新勾选自启动，以写入新路径；
- 取消勾选会删除该项；
- 清理软件若禁止启动项，需要手动放行。

### 5.6 托盘与退出

- 关闭（X）或最小化：隐藏到托盘，任务栏不再显示窗口；
- 托盘双击/“打开设置”：恢复窗口；
- 托盘“退出 KeyTone”：停止键盘钩子、关闭音频流、清理托盘后退出；
- 界面上的“退出”按钮行为相同；
- 单实例运行：重复启动会弹出提示，不会产生第二个托盘图标和第二个键盘钩子。

## 6. 音效文件：添加、替换、扩展

### 6.1 用户目录（推荐，打包后也可用）

把 `.wav` / `.mp3` 放到：

```text
%APPDATA%\KeyTone\sounds\
```

然后打开 KeyTone → “音效反馈”卡片 → “刷新列表”。文件会以“自定义 · 文件名”出现，选中即可。

这个目录与 exe 分离，升级/替换 exe 不会丢失，也不需要重新打包。

### 6.2 替换内置音效（需要重新打包）

内置资源在：

```text
assets\presets\
```

映射关系：

| 文件名 | 下拉框名称 |
| --- | --- |
| `blue_switch.wav` | 清脆青轴 |
| `red_switch.wav` | 低沉红轴 |
| `brown_tactile.wav` | 段落茶轴 |
| `typewriter.wav` | 复古打字机 |

替换方式：

1. 用同名 `.wav` 覆盖文件（推荐 48 kHz、16-bit、单声道，短促音效）；
2. 执行 `python tools/generate_assets.py` **会重新生成并覆盖这些内置 WAV**，所以若要保留自己的文件，就不要运行该脚本，直接进入下一步；
3. 重新打包：
   ```powershell
   .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean KeyTone.spec
   ```
4. 新 exe 会带上替换后的内置音效。

### 6.3 新增内置音效

1. 把 `my_click.wav` 或 `my_click.mp3` 放入 `assets\presets\`；
2. 可选：在 `keytone/sound_library.py` 的 `BUILTIN_LABELS` 增加：
   ```python
   "my_click": "我的音效",
   ```
   不添加时显示自动美化的文件名；
3. 重新打包。

> 打包后的 exe 内的 `_MEIPASS` 目录是临时解压目录，直接修改无效；请用“用户目录”或重新打包。

### 6.4 制作合适音效的小建议

- 取按键按下瞬间的“咔哒”，去掉前后空白，保留 50–300 ms；
- 音量不必很大，程序会归一化，过于尖锐的采样在连打时容易叠成噪声；
- 空格建议用更低沉、稍长的声音；回车/退格可用短促声音；
- 不要把音乐或长环境音作为按键音效，15 秒上限也是为了控制内存。

程序启动时会自动生成 4 套音效；`tools/generate_assets.py` 使用固定随机种子，因此重复生成的 WAV 基本一致。

## 7. 打包单文件 exe

### 7.1 一键打包

双击 `build.bat`，或在项目目录的 PowerShell 中：

```powershell
.\build.ps1
```

脚本会：

1. 创建/复用项目内 `.venv`；
2. 安装 `requirements-dev.txt`；
3. 重新生成内置音效和图标；
4. 调用 PyInstaller；
5. 输出：

```text
dist\KeyTone.exe
```

### 7.2 手动打包命令

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean KeyTone.spec
```

`KeyTone.spec` 已配置：

- `console=False`：不弹黑色控制台；
- `onefile`：只有单个 `KeyTone.exe`；
- 内置 `assets`；
- 自定义 ICO；
- 文件版本信息；
- 不启用 UPX；
- 由 PyInstaller 的 `sounddevice` / `soundfile` hook 收集 PortAudio、libsndfile DLL。

### 7.3 在未安装 Python 的电脑上运行

把 `dist\KeyTone.exe` 复制到目标 Windows 10/11 电脑，双击即可。首次启动单文件 exe 会解压运行时到临时目录，可能比源码运行慢 1–3 秒，这是正常的。

不需要安装 Python、pip、Visual Studio 或音频库；但需要目标机器有可用的音频输出设备。

> exe 未做代码签名，Windows SmartScreen 可能提示“未知发布者”。若你信任构建来源，可选择“更多信息 → 仍要运行”。企业内部使用建议自行签名。

## 8. 配置、日志与数据位置

| 内容 | 位置 |
| --- | --- |
| 配置 | `%APPDATA%\KeyTone\config.json` |
| 用户音效 | `%APPDATA%\KeyTone\sounds\` |
| 日志 | `%APPDATA%\KeyTone\logs\keytone.log` |
| 开机启动项 | `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\KeyTone` |
| 内置音效（源码） | `assets\presets\` |
| 临时调试数据 | 可用环境变量 `KEYTONE_DATA_DIR` 覆盖数据目录 |

日志轮转：单文件约 1.5 MB，保留 3 个历史文件。配置损坏时程序会备份为 `config.broken-时间戳.json` 并使用默认值。

配置示例：

```json
{
  "version": 1,
  "enabled": true,
  "volume": 72,
  "current_sound": "builtin:blue_switch",
  "key_sounds": {
    "space": null,
    "enter": null,
    "backspace": null
  },
  "autostart": false
}
```

## 9. 测试与自检

```powershell
# 单元测试
.\.venv\Scripts\python.exe -m pytest

# 音频设备、采样率、缓冲、延迟和 4 套内置音效试听
.\.venv\Scripts\python.exe tools\audio_probe.py
```

当前测试覆盖 22 个用例：配置容错/损坏备份、音效发现与导入去重、WAV/MP3 解码、重采样、去静音、混音回调、按键去重、`Ctrl+Alt+M` 检测和全局/按键独立音效路由。

手动验收建议：

- [x] 在浏览器/记事本中打字能听到声音；
- [x] 下拉切换音效，下一次按键生效；
- [x] 导入 `.wav` 后出现在列表并试听成功；
- [x] 导入 `.mp3` 后解码成功；
- [x] 空格/回车/退格分别设置独立音效；
- [x] `Ctrl+Alt+M` 静音/恢复，并写入配置；
- [x] 关闭/最小化窗口后托盘继续运行；
- [x] 开机自启动注册表写入/删除；
- [x] 打包 exe 可独立启动（用打包后的 exe 复验）。

## 10. 常见问题

### 没有声音

1. 看设置窗口右上角是否“已启用”，以及是否被 `Ctrl+Alt+M` 静音；
2. 把系统音量、应用音量调高，确认输出设备正确；
3. 运行 `tools\audio_probe.py`，确认是否出现 `Audio stream ready`；
4. 查看 `%APPDATA%\KeyTone\logs\keytone.log` 中的 Audio stream / error；
5. 蓝牙耳机可能比有线延迟高，切换有线设备验证；
6. 如果音频设备在运行中被拔出/切换，当前版本需要重启 KeyTone 重新打开输出流。

### 托盘图标不见了

Windows 11 默认会折叠托盘图标：点任务栏右下角 `^`，把 KeyTone 拖到常驻区域。若托盘初始化失败，日志会有 `Tray icon` 错误，此时关闭窗口会退出程序。

### 快捷键无效

- 确认是按 `Ctrl + Alt + M`，不是 `Ctrl + Shift + M`；
- 某些键盘/输入法会占用组合键；
- 若运行在管理员权限的前台程序上，Windows UIPI 可能阻止普通权限进程接收按键；可尝试以相同权限运行 KeyTone。

### 导入 MP3 失败

`libsndfile` 多数 MP3 可解码，但极少见编码/封装会失败。用音频软件转换为 44.1 kHz 或 48 kHz、16-bit PCM WAV 最稳。

### 开机自启动没有生效

- 注册表路径是当前用户 HKCU，不是 HKLM；
- 检查任务管理器“启动”页是否被禁用；
- 移动 exe 后取消并重新勾选自启动；
- 清理软件可能拦截。

### 重复启动提示“已经在运行”

这是单实例保护。请在系统托盘里打开已有实例；若托盘异常不可见，先在任务管理器结束旧进程，再启动。

### 杀毒软件误报

PyInstaller 单文件程序有时被启发式误报。建议从源码自行构建、对 exe 做代码签名，或在企业安全软件中加白名单。

## 11. 设计边界

- 当前仅支持 Windows 10/11；UI、注册表、WASAPI 均为 Windows 专用。
- 全局快捷键固定为 `Ctrl+Alt+M`，暂不在 UI 中提供改键（可改源码常量后重新打包）。
- 不支持鼠标点击音效，只监听键盘。
- 不支持运行中自动跟随系统默认音频设备切换；切换耳机/扬声器后建议重启。
- 用户音效只做预加载，数量很多或单文件很长时会增加内存；建议保持单个音效短小。
- 程序不记录具体按键内容，只根据按键事件触发声音；日志只记录启动、音频后端和错误。
