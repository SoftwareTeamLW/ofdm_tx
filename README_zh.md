# OFDM Transmit-only

[English](README.md) | [中文](README_zh.md)

OFDM 波形生成与 UHD 发射；不包含接收链路。

> **说明**：本工具是配合 Spectramind 平台接收机实验使用的信号发射工具，仅用于产生实验所需的发射信号；工具本身没有特别意义，不具备独立用途。

## 环境要求

- Python >= 3.8
- 系统 UHD Python 绑定（硬件收发必需，JetPack 上由系统包提供，不能用 pip 安装）：
  `sudo apt install python3-uhd`
- Python 第三方库（可用 pip 安装，见 `requirements.txt`）：
  `numpy`、`scipy`、`PyQt5`、`pyqtgraph`
- 预编译的 `.so` 扩展要求目标机为 CPython 3.10、aarch64-linux（与构建环境一致）

## 安装

在本目录下执行（两者选一）：

```bash
python3 -m pip install -r requirements.txt
python3 -m pip install -e .
```

安装后检查依赖是否齐全（打印 `dependencies OK` 即可）：

```bash
python3 -c "import numpy, scipy, PyQt5, pyqtgraph, uhd; print('dependencies OK')"
```

## 启动

```bash
python3 app.py       # 或安装为包后：ofdm-tx
```

连接 USRP 后，界面会自动扫描并列出 UHD 设备：

1. 在设备下拉框选择设备（列表为空时点击「刷新」重新扫描）；
2. 设置调制方式、导频样式、中心频率、采样率与 TX 增益；
3. 点击「应用并重建」使设置生效；
4. 点击「启动 TX」开始发射，点击「停止 TX」结束。
