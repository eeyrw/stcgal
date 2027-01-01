安装说明
========

stcgal 需要 Python 3.5 或更高版本、`pyserial>=3.0` 和 `tqdm>=4.0.0`。
USB 支持为可选项：

* `usb15`（STC15W4 USB-CDC BSL）需要 `pyusb>=1.0.0b2`。
* `usb8`（STC8/STC32 硬件 USB-HID ISP）优先使用 `hidapi>=0.15.0`
  （`import hid`，兼容 cython-hidapi 或 pyhidapi）；未安装 `hidapi` 时
  会回退到 `pyusb` 中断端点传输。

从源码直接运行
--------------

如果依赖已经安装，可直接运行仓库中的脚本：

```sh
./stcgal.py -h
```

永久安装
--------

* 使用 pip 安装：

  ```sh
  pip3 install stcgal
  ```

  写入系统目录时可能需要管理员/root 权限。

* 安装 USB 额外依赖：

  ```sh
  pip3 install "stcgal[usb]"   # hidapi + pyusb
  pip3 install "stcgal[hid]"   # 仅 hidapi
  ```

* 也可以使用 setuptools 构建安装：

  ```sh
  ./setup.py build
  sudo ./setup.py install
  ```

Linux USB 权限
--------------

`usb15` 或 `usb8` 的 pyusb 回退路径需要访问 raw USB 设备的权限；
`usb8` 使用 hidapi/hidraw 时还需要访问 hidraw 节点：

```sh
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="34bf", ATTR{idProduct}=="1001", MODE="666"' | sudo tee /etc/udev/rules.d/99-STC-ISP.rules
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="34bf", ATTRS{idProduct}=="1001", MODE="666"' | sudo tee -a /etc/udev/rules.d/99-STC-ISP.rules
sudo udevadm control --reload-rules
```

开发与测试
----------

测试套件需要 PyYAML：

```sh
pip3 install PyYAML
python3 -m unittest discover -s tests
```
