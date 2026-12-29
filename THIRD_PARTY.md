# 第三方组件与可选模型

这个归档提供老侯的口播台 1.3.3 的项目源码。依赖通过 `requirements.txt` 安装；构建工具通过 `requirements-build.txt` 安装。这里列出的组件及其材料保留各自版权与许可证。项目的 `GPL-3.0-only` 声明适用于项目自有源码。

## 运行时依赖

| 组件 | 在本程序中的用途 | 许可与来源 |
| --- | --- | --- |
| Python 3.12 | 解释器与标准库 | Python Software Foundation 许可与随发行版的第三方声明。`https://www.python.org/` |
| PySide6 Essentials 6.10.3、Shiboken6 6.10.3、Qt | 原生窗口、文本排版、图标绘制和窗口事件 | 两个 Python 包所列开源选择为 LGPL-3.0-only、GPL-2.0-only 或 GPL-3.0-only。Qt 模块和插件应查相应文件，商业授权另依权利人条款。`https://www.qt.io/qt-for-python` |
| sherpa-onnx 1.13.8、sherpa-onnx-core 1.13.8 | CPU 流式语音识别引擎 | 引擎项目采用 Apache-2.0，底层组件另依其声明。`https://github.com/k2-fsa/sherpa-onnx` |
| pypinyin 0.55.0 | 为口播稿近音匹配提供拼音 | MIT。`https://github.com/mozillazg/python-pinyin` |
| jieba 0.42.1 | 在本机划分中文词语，供当前朗读词的下划线使用 | jieba 项目采用 MIT，词典等数据依其上游声明。`https://github.com/fxsjy/jieba/tree/v0.42.1` |
| NumPy 2.5.5 | 音频数据转换和音量计算 | 多许可分发，以安装包内 `LICENSE.txt` 和各子组件声明为准。`https://numpy.org/` |
| imageio-ffmpeg 0.6.0、FFmpeg | 调用独立进程采集、预览、编码与封装 | Python 封装采用 BSD-2-Clause。Windows wheel 提供的 FFmpeg 为独立组件，具体许可取决于该二进制的构建选项。`https://github.com/imageio/imageio-ffmpeg`、`https://ffmpeg.org/legal.html` |

源代码压缩包不随附 Python 解释器、依赖库、FFmpeg 程序、词典、语音模型或测试音频。补充许可文件夹保留了 GPLv3、LGPLv3、sherpa-onnx 的 Apache 2.0 和 jieba 的 MIT 文本，以便查阅。完整第三方声明应以实际取得的各上游发行物为准。

## 可选语音模型

本项目的识别接口匹配 `sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30`。训练模型及其转换权重与识别引擎分别授权。获取、使用或分发权重前，请自行核对上游模型卡、原始权重与训练数据的有关条件。自有源码许可不授予第三方模型权利。

转换者提供的模型卡说明了原始权重和训练配方。可在模型卡中继续核对其来源与适用条款。[查看该转换模型的模型卡](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30)

## 构建工具与自行分发

PyInstaller 6.22.3 用于本地生成 Windows 文件夹版。其项目列出 GPLv2 或更新版及专用打包例外；例外具体适用范围见上游 `COPYING.txt`。构建还会使用 hooks-contrib、altgraph、packaging、pefile、pywin32-ctypes 和 setuptools，各包分别适用其随附许可。项目资料见 `https://pyinstaller.org/`。

若自行分发构建出的二进制，应另行清点所含解释器、动态库、插件、编解码器及配套的数据和许可。查看当前实际 FFmpeg 构建信息与许可证，可运行以下命令。

```powershell
$ffmpeg = .\.venv\Scripts\python.exe -c "from media import ffmpeg_path; print(ffmpeg_path())"
& $ffmpeg -version
& $ffmpeg -L
```

源代码及构建资料可从 `https://ffmpeg.org/download.html` 获取。Windows 二进制的具体上游应再与本机输出的版本、构建信息及 imageio-ffmpeg 发行材料对应核实。
