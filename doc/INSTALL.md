Installation
============

stcgal requires Python 3.5 or later, `pyserial>=3.0` and `tqdm>=4.0.0`.
USB support is optional:

* `usb15` (STC15W4 USB-CDC BSL) needs `pyusb>=1.0.0b2`.
* `usb8` (STC8/STC32 hardware USB-HID ISP) prefers `hidapi>=0.15.0`
  (`import hid`, compatible with cython-hidapi or pyhidapi). If `hidapi`
  is unavailable, stcgal falls back to `pyusb` interrupt endpoint
  transfers.

Run from a source checkout
--------------------------

If the dependencies above are installed, run directly:

```sh
./stcgal.py -h
```

Permanent installation
----------------------

* Install with pip:

  ```sh
  pip3 install stcgal
  ```

  This may require administrator/root privileges to write to system
  directories.

* Install with the USB extras:

  ```sh
  pip3 install "stcgal[usb]"   # hidapi + pyusb
  pip3 install "stcgal[hid]"   # hidapi only
  ```

* Or build/install with setuptools from the checkout:

  ```sh
  ./setup.py build
  sudo ./setup.py install
  ```

Linux USB permissions
---------------------

For `usb15` or the `usb8` pyusb fallback, allow access to the raw USB
device. For `usb8` with hidapi/hidraw, also allow the hidraw node:

```sh
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="34bf", ATTR{idProduct}=="1001", MODE="666"' | sudo tee /etc/udev/rules.d/99-STC-ISP.rules
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="34bf", ATTRS{idProduct}=="1001", MODE="666"' | sudo tee -a /etc/udev/rules.d/99-STC-ISP.rules
sudo udevadm control --reload-rules
```

Development / tests
-------------------

The test suite requires PyYAML:

```sh
pip3 install PyYAML
python3 -m unittest discover -s tests
```
