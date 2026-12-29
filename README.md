# 老侯的口播台 1.3.3

**PC端口播提词器**，适用于 64 位 Windows 10 / 11。把提词窗拖到镜头旁，给镜头留出空位，稿子可以从镜头左侧接到右侧。你可以手动翻句，也可以配置离线中文语音模型，让稿子跟着你的朗读进度走。

接上摄像头和麦克风，就能在提词窗里开始录制、停止并保存带声音的 MP4。稿件和录像保存在本机，使用这些功能无需 API Key。

## 从源码启动

使用 64 位 Windows 10 或 11 和 64 位 Python 3.12。把源码完整解压到可写入的普通文件夹，打开能看到 `launcher.py` 的目录，在该目录的 PowerShell 中运行以下命令。首次安装依赖需要联网。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe launcher.py
```

如果电脑通过 `python` 启动解释器，可以先用 `python --version` 确认版本为 3.12，再用 `python -m venv .venv` 执行第一步。运行时使用上方虚拟环境中的 `python.exe`。

## 第一次使用

1. 把稿子粘贴进主窗口，或导入 TXT。第一次体验可用 `examples/demo-script.txt`。点“独立提词窗”，拖到镜头旁。点稿中文字可以定位，主窗口的“上一句”“下一句”“回到开头”可手动移动。手动提词可以单独使用。提词窗拖窄时顶栏按钮会换行，也可把提词窗和独立录像预览放到不同屏幕。
2. 连接摄像头和麦克风，分别选择设备，再点“打开预览”。“已发现”表示设备已列出。画面和音频数据到达后才会显示实时状态。打开预览和录像都需要选中这两类设备。
3. 填写标题，选择保存目录和录制规格，从主窗口或提词窗点击“开始录制”。结束时在同一按钮点“停止并保存”。成片是 MP4，原始片段保存在同目录的“录制保护文件”中。

默认规格是 1080p / 60 帧，也可选 4K / 30 帧。支持横竖方向，实际拍摄规格取决于设备和驱动。设备不支持所选规格时，可以改选“跟随摄像头输出”。“摄像头避让”可在提词窗中拖动、调整空白区域，提词界面与成片画面分开。

稿件、上次选择的设备和窗口位置会保存在程序旁的 `个人设置` 中。录像保存在你选择的目录。项目页脚的“开源说明”直接在本机展示本说明、许可证和第三方组件清单。

## 启用离线中文语音跟随

源码包包含手动提词、语音跟随和录像的实现。语音模型由使用者按上游条款另行取得。应用不会自动下载模型。使用的模型名为 `sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30`，匹配的是流式中文 Zipformer Transducer 的这一特定转换版本。请先查看上游模型卡、来源与适用条款，并保留上游说明。

源码运行时从 `launcher.py` 所在目录开始，自行构建的程序从 `.exe` 所在目录开始，建立以下结构。请放入同一版本的全部四个文件。

```text
assets/
  models/
    sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30/
      tokens.txt
      encoder.int8.onnx
      decoder.onnx
      joiner.int8.onnx
```

重新启动，等到界面提示“本机语音识别已就绪”，打开预览并朗读。F6 停止并保存，F7 回到稿首，F8 暂停或继续跟随，F9 开始录制或停止保存，F10 显示提词窗。提词窗和独立预览窗也支持 F6、F7 和 F9。没有模型时仍可手动提词、预览和录像。

模型出处和第三方组件的许可说明见 `THIRD_PARTY.md`。

## 测试与本地构建

以下命令用合成画面和文本验证提词、分词、窗口、设备状态及录制相关逻辑，另生成一份 `check-output\package-check.json` 自检结果。自检不打开摄像头或麦克风。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
.\.venv\Scripts\python.exe launcher.py --check-package .\check-output
```

需要在本机生成可双击的 Windows 文件夹版时，安装构建依赖并运行构建脚本。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe build_package.py
```

结果在 `builds\本次时间\dist\老侯的口播台\`，主程序是 `老侯的口播台.exe`。请保留同目录的 `_internal`。每次构建使用新目录，模型由使用者单独放置。向他人分发另行构建的成品时，还应核对随成品实际分发的 Qt、FFmpeg 和其他依赖的对应许可及源码提供要求。

## 开源许可

本项目的自有程序源码、测试和构建脚本按 GNU 通用公共许可证第 3 版发布，标识为 `GPL-3.0-only`。用户可以依据该版本的条款运行、研究、修改和再分发；分发相应作品时需持续满足许可证的条件。许可证英文全文见根目录 `LICENSE`，同一文本也随附于 `第三方许可/补充许可/GPL-3.0.txt`。

四色图标的绘制代码和矢量源文件位于 `brand.py` 和 `assets/logo.svg`。代码授权与项目名称、标识的品牌使用分别处理。Python 依赖、FFmpeg、词典与可选语音模型分别适用各自的条款。
