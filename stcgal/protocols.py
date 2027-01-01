#
# Copyright (c) 2013-2015 Grigori Goronzy <greg@chown.ath.cx>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#

import serial
import sys
import os
import time
import struct
import re
import errno
from stcgal.models import MCUModelDatabase
from stcgal.utils import Utils
from stcgal.options import Stc89Option
from stcgal.options import Stc12Option
from stcgal.options import Stc12AOption
from stcgal.options import Stc15Option
from stcgal.options import Stc15AOption
from stcgal.options import Stc8Option
from stcgal.options import Stc8h8k64uOption
from stcgal.options import Stc8xOption
from stcgal.stc8meta import (layout_for_magic, flags_for_magic,
    category_for_magic, select_preset_trim)
from abc import ABC
from abc import abstractmethod
import functools
import tqdm

try:
    import usb.core
    import usb.util
    _usb_available = True
except ImportError:
    _usb_available = False

try:
    import hid as _hidapi
    _hid_available = True
except ImportError:
    _hidapi = None
    _hid_available = False


class StcFramingException(Exception):
    """Something wrong with packet framing or checksum"""
    pass


class StcProtocolException(Exception):
    """High-level protocol issue, like wrong packet type"""
    pass


class StcBaseProtocol(ABC):
    """Basic functionality for STC BSL protocols"""

    PACKET_START = bytes([0x46, 0xb9])
    """magic word that starts a packet"""

    PACKET_END = bytes([0x16])
    """magic byte that ends a packet"""

    PACKET_MCU = bytes([0x68])
    """magic byte for packets received from MCU"""

    PACKET_HOST = bytes([0x6a])
    """magic byte for packets sent by host"""

    PARITY = serial.PARITY_NONE
    """parity configuration for serial communication"""

    def __init__(self, port, baud_handshake, baud_transfer):
        self.port = port
        self.baud_handshake = baud_handshake
        self.baud_transfer = baud_transfer

        self.mcu_magic = 0
        self.mcu_clock_hz = 0.0
        self.mcu_bsl_version = ""
        self.options = None
        self.model = None
        self.split_eeprom = None
        self.split_code = None
        self.uid = None
        self.debug = False
        self.status_packet = None
        self.protocol_name = None
        self.progress = None
        self.progress_cb = self.progress_bar_cb
        self.linearBaseAddress = 0
        self.code_data = None

    def progress_text_cb(self, current, written, maximum):
        print(current, written, maximum)

    def progress_bar_cb(self, current, written, maximum):
        if not self.progress:
            self.progress = tqdm.tqdm(
                total = maximum,
                unit = " Bytes",
                desc = "Writing flash"
                )
        self.progress.update(written)
        if current == maximum:
            self.progress.close()

    def dump_packet(self, data, receive=True):
        if self.debug:
            print("%s Packet data: %s" % (("<-" if receive else "->"),
                  Utils.hexstr(data, " ")), file=sys.stderr)

    def read_bytes_safe(self, num):
        """Read data from serial port with timeout handling

        Read timeouts should raise an exception, that is the Python way."""

        data = self.ser.read(num)
        if len(data) != num:
            raise serial.SerialTimeoutException("read timeout")

        return data

    def extract_payload(self, packet):
        """Extract the payload of a packet"""

        if packet[-1] != self.PACKET_END[0]:
            self.dump_packet(packet)
            raise StcFramingException("incorrect frame end")

        return packet[5:-1]

    @abstractmethod
    def write_packet(self, packet_data, epilogue_len = 0):
        pass

    def read_packet(self):
        """Read and check packet from MCU.

        Reads a packet of data from the MCU and and do
        validity and checksum checks on it.

        Returns packet payload or None in case of an error.
        """

        # read and check frame start magic
        packet = bytes()
        packet += self.read_bytes_safe(1)
        # Some (?) BSL versions don't send a frame start with the status
        # packet. Let's be liberal and accept that always, just in case.
        if packet[0] == self.PACKET_MCU[0]:
            packet = self.PACKET_START + self.PACKET_MCU
        else:
            if packet[0] != self.PACKET_START[0]:
                self.dump_packet(packet)
                raise StcFramingException("incorrect frame start")
            packet += self.read_bytes_safe(1)
            if packet[1] != self.PACKET_START[1]:
                self.dump_packet(packet)
                raise StcFramingException("incorrect frame start")

            # read direction
            packet += self.read_bytes_safe(1)
            if packet[2] != self.PACKET_MCU[0]:
                self.dump_packet(packet)
                raise StcFramingException("incorrect packet direction magic")

        # read length
        packet += self.read_bytes_safe(2)

        # read packet data
        packet_len, = struct.unpack(">H", packet[3:5])
        packet += self.read_bytes_safe(packet_len - 3)

        # verify checksum and extract payload
        payload = self.extract_payload(packet)

        self.dump_packet(packet, receive=True)

        # payload only is returned
        return payload

    def print_mcu_info(self):
        """Print MCU status information"""

        MCUModelDatabase.print_model_info(self.model)
        print("Target frequency: %.3f MHz" % (self.mcu_clock_hz / 1E6))
        print("Target BSL version: %s" % self.mcu_bsl_version)

    def pulse(self, character=b"\x7f", timeout=0):
        """Send a sequence of bytes for synchronization with MCU"""

        duration = 0
        while True:
            if timeout > 0 and duration > timeout:
                raise serial.SerialTimeoutException("pulse timeout")
            self.ser.write(character)
            self.ser.flush()
            time.sleep(0.030)
            duration += 0.030
            if self.ser.inWaiting() > 0: break

    def initialize_model(self):
        """Initialize model-specific information"""

        self.mcu_magic, = struct.unpack(">H", self.status_packet[20:22])
        try:
            self.model = MCUModelDatabase.find_model(self.mcu_magic)
        except NameError:
            msg = ("WARNING: Unknown model %02X%02X!" %
                (self.mcu_magic >> 8, self.mcu_magic & 0xff))
            print(msg, file=sys.stderr)
            self.model = MCUModelDatabase.MCUModel(name="UNKNOWN",
                magic=self.mcu_magic, total=63488, code=63488, eeprom=0)
        except ValueError as ex:
            raise StcProtocolException(ex)

        # special case for duplicated mcu magic,
        #   0xf294 (STC15F104W, STC15F104E)
        #   0xf2d4 (STC15L104W, STC15L104E)
        # duplicated mcu magic can be found using command,
        #   grep -o 'magic=[^,]*' models.py | sort | uniq -d
        if self.mcu_magic in (0xF294, 0xF2D4):
            mcu_name = self.model.name[:-1]
            mcu_name += "E" if self.status_packet[17] < 0x70 else "W"
            self.model = self.model._replace(name = mcu_name)

    def get_status_packet(self):
        """Read and decode status packet"""

        packet = self.read_packet()
        if packet[0] == 0x80:
            # need to re-ack
            self.ser.parity = serial.PARITY_EVEN
            packet = (self.PACKET_START
                      + self.PACKET_HOST
                      + bytes([0x00, 0x07, 0x80, 0x00, 0xF1])
                      + self.PACKET_END)
            self.dump_packet(packet, receive=False)
            self.ser.write(packet)
            self.ser.flush()
            self.pulse()
            packet = self.read_packet()
        return packet

    def get_iap_delay(self, clock_hz):
        """IAP wait states for STC12A+ (according to datasheet(s))"""

        iap_wait = 0x80
        if clock_hz < 1E6: iap_wait = 0x87
        elif clock_hz < 2E6: iap_wait = 0x86
        elif clock_hz < 3E6: iap_wait = 0x85
        elif clock_hz < 6E6: iap_wait = 0x84
        elif clock_hz < 12E6: iap_wait = 0x83
        elif clock_hz < 20E6: iap_wait = 0x82
        elif clock_hz < 24E6: iap_wait = 0x81

        return iap_wait

    def set_option(self, name, value):
        self.options.set_option(name, value)

    def reset_device(self, resetcmd=False, resetpin=False, invertreset=False):
        if not resetcmd:
            print("Cycling power: ", end="")
            sys.stdout.flush()
            
            if resetpin == "rts":
                self.ser.setRTS(True)
            elif resetpin == "dtr":
                self.ser.setDTR(True)
            elif resetpin == "rts_inverted":
                self.ser.setRTS(False)
            else: # dtr_inverted
                self.ser.setDTR(False)
				
            time.sleep(0.25)
            
            if resetpin == "rts":
                self.ser.setRTS(False)
            elif resetpin == "dtr":
                self.ser.setDTR(False)
            elif resetpin == "rts_inverted":
                self.ser.setRTS(True)
            else: # dtr_inverted
                self.ser.setDTR(True)
				
            time.sleep(0.030)
            print("done")
        else:
            print("Cycling power via shell cmd: " + resetcmd)
            os.system(resetcmd)

        print("Waiting for MCU: ", end="")
        sys.stdout.flush()

    def connect(self, autoreset=False, resetcmd=False, resetpin=False):
        """Connect to MCU and initialize communication.

        Set up serial port, send sync sequence and get part info.
        """

        self.ser = serial.Serial(port=self.port, parity=self.PARITY)
        # set baudrate separately to work around a bug with the CH340 driver
        # on older Linux kernels
        self.ser.baudrate = self.baud_handshake

        # fast timeout values to deal with detection errors
        self.ser.timeout = 0.5
        self.ser.interCharTimeout = 0.5

        # avoid glitches if there is something in the input buffer
        self.ser.flushInput()

        if autoreset:
            self.reset_device(resetcmd, resetpin)
        else:
            print("Waiting for MCU, please cycle power: ", end="")
            sys.stdout.flush()

        # send sync, and wait for MCU response
        # ignore errors until we see a valid response
        self.status_packet = None
        while not self.status_packet:
            try:
                self.pulse()
                self.status_packet = self.get_status_packet()
                if len(self.status_packet) < 23:
                    raise StcProtocolException("status packet too short")
            except (StcFramingException, serial.SerialTimeoutException): pass
        print("done")

        # conservative timeout values
        self.ser.timeout = 15.0
        self.ser.interCharTimeout = 1.0

        self.initialize_model()

    @abstractmethod
    def initialize_status(self, status_packet):
        """Initialize internal state from status packet"""
        pass

    @abstractmethod
    def initialize_options(self, status_packet):
        """Initialize options from status packet"""
        pass

    def initialize(self, base_protocol=None):
        """
        Initialize from another instance. This is an alternative for calling
        connect() and is used by protocol autodetection.
        """
        if base_protocol:
            self.ser = base_protocol.ser
            self.ser.parity = self.PARITY
            packet = base_protocol.status_packet
            packet = (self.PACKET_START
                      + self.PACKET_MCU
                      + struct.pack(">H", len(packet) + 4)
                      + packet
                      + self.PACKET_END)
            self.status_packet = self.extract_payload(packet)
            self.mcu_magic = base_protocol.mcu_magic
            self.model = base_protocol.model

        self.initialize_status(self.status_packet)
        self.print_mcu_info()
        self.initialize_options(self.status_packet)

    def disconnect(self):
        """Disconnect from MCU"""

        # reset mcu
        packet = bytes([0x82])
        self.write_packet(packet)
        self.ser.close()
        print("Disconnected!")


class StcAutoProtocol(StcBaseProtocol):
    """
    Protocol handler for autodetection of protocols. Does not implement full
    functionality for any device class.
    """

    def initialize_model(self):
        super().initialize_model()

        protocol_database = [("stc89", r"STC(89|90)(C|LE)\d"),
                             ("stc12a", r"STC12(C|LE)\d052"),
                             ("stc12b", r"STC12(C|LE)(52|56)"),
                             ("stc12", r"(STC|IAP)(10|11|12)\D"),
                             ("stc15a", r"(STC|IAP)15[FL][012]0\d(E|EA|)$"),
                             ("stc15", r"(STC|IAP|IRC)15\D"),
                             ("stc8g", r"STC8H1K\d\d(T)?$"),
                             ("stc8d", r"STC8H"),
                             ("stc8g", r"STC8G"),
                             ("stc8d", r"AI8H1K\d\d(T)?$"),
                             ("stc8d", r"AI8H"),
                             ("stc8g", r"AI8G"),
                             ("stc8d", r"STC8C"),
                             ("stc8d", r"AI8C"),
                             ("stc8d", r"AI8A"),
                             ("stc8d", r"AI8S"),
                             ("stc8d", r"STC32"),
                             ("stc8d", r"AI32"),
                             ("stc8d", r"STC8051U"),
                             ("stc8d", r"AI8051U"),
                             ("stc8d", r"STC8A8K\d\dD\d"),
                             ("stc8", r"STC8\D")]

        for protocol_name, pattern in protocol_database:
            if re.match(pattern, self.model.name):
                self.protocol_name = protocol_name
                break
        else:
            self.protocol_name = None

    def initialize_options(self, status_packet):
        raise NotImplementedError

    def initialize_status(self, status_packet):
        raise NotImplementedError

    def write_packet(self, packet_data, epilogue_len = 0):
        raise NotImplementedError


class Stc89Protocol(StcBaseProtocol):
    """Protocol handler for STC 89/90 series"""

    PARITY = serial.PARITY_NONE
    """Parity configuration - these don't use any parity"""

    PROGRAM_BLOCKSIZE = 128
    """block size for programming flash"""

    def __init__(self, port, baud_handshake, baud_transfer):
        StcBaseProtocol.__init__(self, port, baud_handshake, baud_transfer)

        self.cpu_6t = None

    def extract_payload(self, packet):
        """Verify the checksum of packet and return its payload"""

        packet_csum = packet[-2]
        calc_csum = sum(packet[2:-2]) & 0xff
        if packet_csum != calc_csum:
            self.dump_packet(packet)
            raise StcFramingException("packet checksum mismatch")

        payload = StcBaseProtocol.extract_payload(self, packet)
        return payload[:-1]

    def write_packet(self, packet_data, epilogue_len = 0):
        """Send packet to MCU.

        Constructs a packet with supplied payload and sends it to the MCU.
        """

        # frame start and direction magic
        packet = bytes()
        packet += self.PACKET_START
        packet += self.PACKET_HOST

        # packet length and payload
        packet += struct.pack(">H", len(packet_data) + 5)
        packet += packet_data

        # checksum and end code
        packet += bytes([sum(packet[2:]) & 0xff])
        packet += self.PACKET_END

        self.dump_packet(packet, receive=False)
        self.ser.write(packet)
        self.ser.flush()

    def get_status_packet(self):
        """Read and decode status packet"""

        status_packet = self.read_packet()
        if status_packet[0] != 0x00:
            raise StcProtocolException("incorrect magic in status packet")
        return status_packet

    def initialize_options(self, status_packet):
        """Initialize options"""

        if len(status_packet) < 20:
            raise StcProtocolException("invalid options in status packet")

        self.options = Stc89Option(status_packet[19])
        self.options.print()

    def calculate_baud(self):
        """Calculate MCU baudrate setting.

        Calculate appropriate baudrate settings for the MCU's UART,
        according to clock frequency and requested baud rate.
        """

        # timing is different in 6T mode
        sample_rate = 16 if self.cpu_6t else 32
        # baudrate is directly controlled by programming the MCU's BRT register
        brt = 65536 - round((self.mcu_clock_hz) / (self.baud_transfer * sample_rate))
        brt_csum = (2 * (256 - brt)) & 0xff
        baud_actual = (self.mcu_clock_hz) / (sample_rate * (65536 - brt))
        baud_error = (abs(self.baud_transfer - baud_actual) * 100.0) / self.baud_transfer
        if baud_error > 5.0:
            print("WARNING: baudrate error is %.2f%%. You may need to set a slower rate." %
                  baud_error, file=sys.stderr)

        # IAP wait states (according to datasheet(s))
        iap_wait = 0x80
        if self.mcu_clock_hz < 5E6: iap_wait = 0x83
        elif self.mcu_clock_hz < 10E6: iap_wait = 0x82
        elif self.mcu_clock_hz < 20E6: iap_wait = 0x81

        # MCU delay after switching baud rates
        delay = 0xa0

        return brt, brt_csum, iap_wait, delay

    def initialize_status(self, status_packet):
        """Decode status packet and store basic MCU info"""

        self.cpu_6t = not bool(status_packet[19] & 1)

        cpu_t = 6.0 if self.cpu_6t else 12.0
        freq_counter = 0
        for i in range(8):
            freq_counter += struct.unpack(">H", status_packet[1+2*i:3+2*i])[0]
        freq_counter /= 8.0
        self.mcu_clock_hz = (self.baud_handshake * freq_counter * cpu_t) / 7.0

        bl_version, bl_stepping = struct.unpack("BB", status_packet[17:19])
        self.mcu_bsl_version = "%d.%d%s" % (bl_version >> 4, bl_version & 0x0f,
                                            chr(bl_stepping))

    def handshake(self):
        """Switch to transfer baudrate

        Switches to transfer baudrate and verifies that the setting works with
        a ping-pong exchange of packets."""

        # check new baudrate
        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        brt, brt_csum, iap, delay = self.calculate_baud()
        print("checking ", end="")
        sys.stdout.flush()
        packet = bytes([0x8f])
        packet += struct.pack(">H", brt)
        packet += bytes([0xff - (brt >> 8), brt_csum, delay, iap])
        self.write_packet(packet)
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer
        response = self.read_packet()
        self.ser.baudrate = self.baud_handshake
        if response[0] != 0x8f:
            raise StcProtocolException("incorrect magic in handshake packet")

        # switch to baudrate
        print("setting ", end="")
        sys.stdout.flush()
        packet = bytes([0x8e])
        packet += struct.pack(">H", brt)
        packet += bytes([0xff - (brt >> 8), brt_csum, delay])
        self.write_packet(packet)
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer
        response = self.read_packet()
        if response[0] != 0x8e:
            raise StcProtocolException("incorrect magic in handshake packet")

        # ping-pong test
        print("testing ", end="")
        sys.stdout.flush()
        packet = bytes([0x80, 0x00, 0x00, 0x36, 0x01])
        packet += struct.pack(">H", self.mcu_magic)
        for _ in range(4):
            self.write_packet(packet)
            response = self.read_packet()
            if response[0] != 0x80:
                raise StcProtocolException("incorrect magic in handshake packet")

        print("done")

    def erase_flash(self, erase_size, _):
        """Erase the MCU's flash memory.

        Erase the flash memory with a block-erase command.
        flash_size is ignored; not used on STC 89 series.
        """

        blks = ((erase_size + 511) // 512) * 2
        print("Erasing %d blocks: " % blks, end="")
        sys.stdout.flush()
        packet = bytes([0x84, blks, 0x33, 0x33, 0x33, 0x33, 0x33, 0x33])
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x80:
            raise StcProtocolException("incorrect magic in erase packet")
        print("done")

    def program_flash(self, data):
        """Program the MCU's flash memory.

        Write data into flash memory, using the PROGRAM_BLOCKSIZE
        as the block size (depends on MCU's RAM size).
        """

        for i in range(0, len(data), self.PROGRAM_BLOCKSIZE):
            packet = bytes(3)
            packet += struct.pack(">H", i)
            packet += struct.pack(">H", self.PROGRAM_BLOCKSIZE)
            packet += data[i:i+self.PROGRAM_BLOCKSIZE]
            while len(packet) < self.PROGRAM_BLOCKSIZE + 7: packet += b"\x00"
            csum = sum(packet[7:]) & 0xff
            self.write_packet(packet)
            response = self.read_packet()
            if len(response) < 1 or response[0] != 0x80:
                raise StcProtocolException("incorrect magic in write packet")
            elif len(response) < 2 or response[1] != csum:
                raise StcProtocolException("verification checksum mismatch")
            self.progress_cb(i, self.PROGRAM_BLOCKSIZE, len(data))
        self.progress_cb(len(data), self.PROGRAM_BLOCKSIZE, len(data))

    def program_options(self):
        """Program option byte into flash"""

        print("Setting options: ", end="")
        sys.stdout.flush()
        msr = self.options.get_msr()
        packet = bytes([0x8d, msr, 0xff, 0xff, 0xff])
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x8d:
            raise StcProtocolException("incorrect magic in option packet")
        print("done")


class Stc89AProtocol(StcBaseProtocol):
    """Protocol handler for STC 89/90 series"""

    PARITY = serial.PARITY_NONE
    """Parity configuration - these don't use any parity"""

    PROGRAM_BLOCKSIZE = 128
    """block size for programming flash"""

    def __init__(self, port, baud_handshake, baud_transfer):
        StcBaseProtocol.__init__(self, port, baud_handshake, baud_transfer)

        self.cpu_6t = None

    def extract_payload(self, packet):
        """Verify the checksum of packet and return its payload"""

        packet_csum = packet[-2] + (packet[-3] << 8)
        calc_csum = sum(packet[2:-3]) & 0xffff
        if packet_csum != calc_csum:
            self.dump_packet(packet)
            raise StcFramingException("packet checksum mismatch")

        payload = StcBaseProtocol.extract_payload(self, packet)
        return payload[:-1]

    def write_packet(self, packet_data):
        """Send packet to MCU.

        Constructs a packet with supplied payload and sends it to the MCU.
        """

        # frame start and direction magic
        packet = bytes()
        packet += self.PACKET_START
        packet += self.PACKET_HOST

        # packet length and payload
        packet += struct.pack(">H", len(packet_data) + 6)
        packet += packet_data

        # checksum and end code
        packet += struct.pack(">H", sum(packet[2:]) & 0xffff)
        packet += self.PACKET_END

        self.dump_packet(packet, receive=False)
        self.ser.write(packet)
        self.ser.flush()

    def get_status_packet(self):
        """Read and decode status packet"""

        status_packet = self.read_packet()
        if status_packet[0] != 0x50:
            raise StcProtocolException("incorrect magic in status packet" + str(status_packet[0]))
        return status_packet

    def initialize_options(self, status_packet):
        """Initialize options"""

        if len(status_packet) < 20:
            raise StcProtocolException("invalid options in status packet")
        self.options = Stc89Option(status_packet[1])
        self.options.print()

        self.ser.parity = "E"

    def calculate_baud(self):
        """Calculate MCU baudrate setting.

        Calculate appropriate baudrate settings for the MCU's UART,
        according to clock frequency and requested baud rate.
        """

        # timing is different in 6T mode
        sample_rate = 32 #if self.cpu_6t else 32
        # baudrate is directly controlled by programming the MCU's BRT register
        brt = 65536 - round((self.mcu_clock_hz) / (self.baud_transfer * sample_rate))
        
        baud_actual = (self.mcu_clock_hz) / (sample_rate * (65536 - brt))
        baud_error = (abs(self.baud_transfer - baud_actual) * 100.0) / self.baud_transfer
        if baud_error > 5.0:
            print("WARNING: baudrate error is %.2f%%. You may need to set a slower rate." %
                  baud_error, file=sys.stderr)

        # IAP wait states (according to datasheet(s))
        iap_wait = 0x80
        if self.mcu_clock_hz < 10E6: iap_wait = 0x83
        elif self.mcu_clock_hz < 30E6: iap_wait = 0x82
        elif self.mcu_clock_hz < 50E6: iap_wait = 0x81

        # MCU delay after switching baud rates
        delay = 0xa0

        return brt, iap_wait

    def initialize_status(self, status_packet):
        """Decode status packet and store basic MCU info"""

        self.cpu_6t = not bool(status_packet[1] & 1)

        freq_counter = struct.unpack(">H", status_packet[13:15])[0]
        self.mcu_clock_hz = (12 * freq_counter * self.baud_handshake)

        bl_version, bl_stepping = struct.unpack("BB", status_packet[17:19])
        bl_minor = status_packet[22] & 0x0f
        self.mcu_bsl_version = "%d.%d.%d%s" % (bl_version >> 4, bl_version & 0x0f,
                                               bl_minor, chr(bl_stepping))

    def handshake(self):
        """Switch to transfer baudrate

        Switches to transfer baudrate and verifies that the setting works with
        a ping-pong exchange of packets."""

        # check new baudrate
        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        brt,iap = self.calculate_baud()
        print("checking ", end="")
        sys.stdout.flush()
        packet = bytes([0x01])
        packet += struct.pack(">H", brt)
        packet += bytes([iap])
        self.write_packet(packet)
        time.sleep(0.2)
        print(self.baud_transfer)
        response = self.read_packet()
        
        if response[0] != 0x01:
            raise StcProtocolException("incorrect magic in handshake packet")

        self.ser.baudrate = self.baud_transfer

        # ping-pong test
        print("testing ", end="")
        sys.stdout.flush()
        packet = bytes([0x05, 0x00, 0x00, 0x46, 0xB9])
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x05:
            raise StcProtocolException("incorrect magic in handshake packet")

        print("done")

    def reset_device(self, resetcmd=False):
        if not resetcmd:
            print("Cycling power: ", end="")
            sys.stdout.flush()
            self.ser.setDTR(False)
            time.sleep(0.5)
            self.ser.setDTR(True)
            print("done")
        else:
            print("Cycling power via shell cmd: " + resetcmd)
            os.system(resetcmd)

        print("Waiting for MCU: ", end="")
        sys.stdout.flush()

    def erase_flash(self, erase_size, _):
        """Erase the MCU's flash memory.

        Erase the flash memory with a block-erase command.
        flash_size is ignored; not used on STC 89 series.
        """

        print("Erasing All blocks: ", end="")
        sys.stdout.flush()
        packet = bytes([0x03, 0x00, 0x00, 0x46, 0xB9])
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x03:
            raise StcProtocolException("incorrect magic in erase packet")

        print("MCU ID: {:x}{:x}{:x}{:x}{:x}{:x}{:x}".format(response[1],response[2],response[3]
        ,response[4],response[5],response[6],response[7]))

        print("done")

    def program_flash(self, data):
        """Program the MCU's flash memory.

        Write data into flash memory, using the PROGRAM_BLOCKSIZE
        as the block size (depends on MCU's RAM size).
        """
        p = 0

        for i in range(0, len(data), self.PROGRAM_BLOCKSIZE):
            packet = bytes(3)
            if p == 0:
                packet = bytes([0x22,0x00,0x00])
            else:
                packet = bytes([0x02])
                packet += int(128 * p).to_bytes(length=2, byteorder='big', signed=True)

            
            p = p + 1
            packet += bytes([0x46, 0xB9])
            packet += data[i:i+self.PROGRAM_BLOCKSIZE]
            
            self.write_packet(packet)

            response = self.read_packet()
            if len(response) < 1 or response[0] != 0x02:
                raise StcProtocolException("incorrect magic in write packet")

            self.progress_cb(i, self.PROGRAM_BLOCKSIZE, len(data))
        self.progress_cb(len(data), self.PROGRAM_BLOCKSIZE, len(data))

    def program_options(self):
        """Program option byte into flash"""

        print("Setting options: ")
        sys.stdout.flush()
        msr = self.options.get_msr()
        packet = bytes([0x04,0x00,0x00,0x46,0xB9, msr])
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x04:
            raise StcProtocolException("incorrect magic in option packet")
        print("done")
    
    def disconnect(self):
        """Disconnect from MCU"""

        # reset mcu
        packet = bytes([0xFF])
        self.write_packet(packet)
        self.ser.close()
        print("Disconnected!")


class Stc12AOptionsMixIn:
    def program_options(self):
        print("Setting options: ", end="")
        sys.stdout.flush()
        msr = self.options.get_msr()
        packet = bytes([0x8d, msr[0], msr[1], msr[2], 0xff, msr[3]])
        packet += struct.pack(">I", int(self.mcu_clock_hz))
        packet += bytes([msr[3]])
        packet += bytes([0xff, msr[0], msr[1], 0xff, 0xff, 0xff, 0xff, msr[2]])
        packet += bytes([0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff])
        packet += struct.pack(">I", int(self.mcu_clock_hz))
        packet += bytes([0xff, 0xff, 0xff])

        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x80:
            raise StcProtocolException("incorrect magic in option packet")

        # XXX: this is done by STC-ISP on newer parts. not sure why, but let's
        # just replicate it, just to be sure.
        if self.bsl_version >= 0x66:
            packet = bytes([0x50])
            self.write_packet(packet)
            response = self.read_packet()
            if response[0] != 0x10:
                raise StcProtocolException("incorrect magic in option packet")

        print("done")


class Stc12AProtocol(Stc12AOptionsMixIn, Stc89Protocol):

    """countdown value for flash erase"""
    ERASE_COUNTDOWN = 0x0d

    def __init__(self, port, baud_handshake, baud_transfer):
        Stc89Protocol.__init__(self, port, baud_handshake, baud_transfer)

    def initialize_status(self, status_packet):
        """Decode status packet and store basic MCU info"""

        freq_counter = 0
        for i in range(8):
            freq_counter += struct.unpack(">H", status_packet[1+2*i:3+2*i])[0]
        freq_counter /= 8.0
        self.mcu_clock_hz = (self.baud_handshake * freq_counter * 12.0) / 7.0

        bl_version, bl_stepping = struct.unpack("BB", status_packet[17:19])
        self.mcu_bsl_version = "%d.%d%s" % (bl_version >> 4, bl_version & 0x0f,
                                            chr(bl_stepping))

        self.bsl_version = bl_version

    def calculate_baud(self):
        """Calculate MCU baudrate setting.

        Calculate appropriate baudrate settings for the MCU's UART,
        according to clock frequency and requested baud rate.
        """

        # baudrate is directly controlled by programming the MCU's BRT register
        brt = 256 - round((self.mcu_clock_hz) / (self.baud_transfer * 16))
        if brt <= 1 or brt > 255:
            raise StcProtocolException("requested baudrate cannot be set")
        brt_csum = (2 * (256 - brt)) & 0xff
        baud_actual = (self.mcu_clock_hz) / (16 * (256 - brt))
        baud_error = (abs(self.baud_transfer - baud_actual) * 100.0) / self.baud_transfer
        if baud_error > 5.0:
            print("WARNING: baudrate error is %.2f%%. You may need to set a slower rate." %
                  baud_error, file=sys.stderr)

        # IAP wait states
        iap_wait = self.get_iap_delay(self.mcu_clock_hz)

        # MCU delay after switching baud rates
        delay = 0x80

        return brt, brt_csum, iap_wait, delay

    def initialize_options(self, status_packet):
        """Initialize options"""

        if len(status_packet) < 31:
            raise StcProtocolException("invalid options in status packet")

        # create option state
        self.options = Stc12AOption(status_packet[23:26] + status_packet[29:30])
        self.options.print()

    def handshake(self):
        """Do baudrate handshake

        Initiate and do the (rather complicated) baudrate handshake.
        """

        # start baudrate handshake
        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        brt, brt_csum, iap, delay = self.calculate_baud()
        print("checking ", end="")
        sys.stdout.flush()
        packet = bytes([0x8f, 0xc0, brt, 0x3f, brt_csum, delay, iap])
        self.write_packet(packet)
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer
        response = self.read_packet()
        self.ser.baudrate = self.baud_handshake
        if response[0] != 0x8f:
            raise StcProtocolException("incorrect magic in handshake packet")

        # switch to the settings
        print("setting ", end="")
        sys.stdout.flush()
        packet = bytes([0x8e, 0xc0, brt, 0x3f, brt_csum, delay])
        self.write_packet(packet)
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer
        response = self.read_packet()
        if response[0] != 0x8e:
            raise StcProtocolException("incorrect magic in handshake packet")

        # ping-pong test
        print("testing ", end="")
        sys.stdout.flush()
        packet = bytes([0x80, 0x00, 0x00, 0x36, 0x01])
        packet += struct.pack(">H", self.mcu_magic)
        for _ in range(4):
            self.write_packet(packet)
            response = self.read_packet()
            if response[0] != 0x80:
                raise StcProtocolException("incorrect magic in handshake packet")

        print("done")

    def erase_flash(self, erase_size, flash_size):
        """Erase the MCU's flash memory.

        Erase the flash memory with a block-erase command.
        """

        blks = ((erase_size + 511) // 512) * 2
        size = ((flash_size + 511) // 512) * 2
        print("Erasing %d blocks: " % blks, end="")
        sys.stdout.flush()
        packet = bytes([0x84, 0xff, 0x00, blks, 0x00, 0x00, size,
                        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                        0x00, 0x00, 0x00, 0x00, 0x00])
        for i in range(0x80, self.ERASE_COUNTDOWN, -1): packet += bytes([i])
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x80:
            raise StcProtocolException("incorrect magic in erase packet")
        print("done")


class Stc12OptionsMixIn:
    def program_options(self):
        print("Setting options: ", end="")
        sys.stdout.flush()
        msr = self.options.get_msr()
        # XXX: it's not 100% clear if the index of msr[3] is consistent
        # between devices, so write it to both indices.
        packet = bytes([0x8d, msr[0], msr[1], msr[2], msr[3],
                        0xff, 0xff, 0xff, 0xff, msr[3], 0xff,
                        0xff, 0xff, 0xff, 0xff, 0xff, 0xff])

        packet += struct.pack(">I", int(self.mcu_clock_hz))
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x50:
            raise StcProtocolException("incorrect magic in option packet")
        print("done")

        # If UID wasn't sent with erase acknowledge, it should be in this packet
        if not self.uid:
            self.uid = response[18:25]

        print("Target UID: %s" % Utils.hexstr(self.uid))


class Stc12BaseProtocol(StcBaseProtocol):
    """Base class for STC 10/11/12 series protocol handlers"""

    PROGRAM_BLOCKSIZE = 128
    """block size for programming flash"""

    ERASE_COUNTDOWN = 0x0d
    """countdown value for flash erase"""

    PARITY = serial.PARITY_EVEN
    """Parity for error correction was introduced with STC12"""

    def __init__(self, port, baud_handshake, baud_transfer):
        StcBaseProtocol.__init__(self, port, baud_handshake, baud_transfer)

    def extract_payload(self, packet):
        """Verify the checksum of packet and return its payload"""

        packet_csum, = struct.unpack(">H", packet[-3:-1])
        calc_csum = sum(packet[2:-3]) & 0xffff
        if packet_csum != calc_csum:
            self.dump_packet(packet)
            raise StcFramingException("packet checksum mismatch")

        payload = StcBaseProtocol.extract_payload(self, packet)
        return payload[:-2]

    def write_packet(self, packet_data, epilogue_len = 0):
        """Send packet to MCU.

        Constructs a packet with supplied payload and sends it to the MCU.
        """

        # frame start and direction magic
        packet = bytes()
        packet += self.PACKET_START
        packet += self.PACKET_HOST

        # packet length and payload
        packet += struct.pack(">H", len(packet_data) + 6)
        packet += packet_data

        # checksum and end code
        packet += struct.pack(">H", sum(packet[2:]) & 0xffff)
        packet += self.PACKET_END
        
        i = 0
        while i < epilogue_len:
            packet += bytes([0x66])
            i += 1

        self.dump_packet(packet, receive=False)
        self.ser.write(packet)
        self.ser.flush()

    def initialize_status(self, status_packet):
        """Decode status packet and store basic MCU info"""

        freq_counter = 0
        for i in range(8):
            freq_counter += struct.unpack(">H", status_packet[1+2*i:3+2*i])[0]
        freq_counter /= 8.0
        self.mcu_clock_hz = (self.baud_handshake * freq_counter * 12.0) / 7.0

        bl_version, bl_stepping = struct.unpack("BB", status_packet[17:19])
        self.mcu_bsl_version = "%d.%d%s" % (bl_version >> 4, bl_version & 0x0f,
                                            chr(bl_stepping))

        self.bsl_version = bl_version

    def calculate_baud(self):
        """Calculate MCU baudrate setting.

        Calculate appropriate baudrate settings for the MCU's UART,
        according to clock frequency and requested baud rate.
        """

        # baudrate is directly controlled by programming the MCU's BRT register
        brt = 256 - round((self.mcu_clock_hz) / (self.baud_transfer * 16))
        if brt <= 1 or brt > 255:
            raise StcProtocolException("requested baudrate cannot be set")
        brt_csum = (2 * (256 - brt)) & 0xff
        baud_actual = (self.mcu_clock_hz) / (16 * (256 - brt))
        baud_error = (abs(self.baud_transfer - baud_actual) * 100.0) / self.baud_transfer
        if baud_error > 5.0:
            print("WARNING: baudrate error is %.2f%%. You may need to set a slower rate." %
                  baud_error, file=sys.stderr)

        # IAP wait states
        iap_wait = self.get_iap_delay(self.mcu_clock_hz)

        # MCU delay after switching baud rates
        delay = 0x80

        return brt, brt_csum, iap_wait, delay

    def initialize_options(self, status_packet):
        """Initialize options"""

        if len(status_packet) < 29:
            raise StcProtocolException("invalid options in status packet")

        # create option state
        self.options = Stc12Option(status_packet[23:26] + status_packet[27:28])
        self.options.print()

    def handshake(self):
        """Do baudrate handshake

        Initate and do the (rather complicated) baudrate handshake.
        """

        # start baudrate handshake
        brt, brt_csum, iap, delay = self.calculate_baud()
        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        packet = bytes([0x50, 0x00, 0x00, 0x36, 0x01])
        packet += struct.pack(">H", self.mcu_magic)
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x8f:
            raise StcProtocolException("incorrect magic in handshake packet")

        # test new settings
        print("testing ", end="")
        sys.stdout.flush()
        packet = bytes([0x8f, 0xc0, brt, 0x3f, brt_csum, delay, iap])
        self.write_packet(packet)
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer
        response = self.read_packet()
        self.ser.baudrate = self.baud_handshake
        if response[0] != 0x8f:
            raise StcProtocolException("incorrect magic in handshake packet")

        # switch to the settings
        print("setting ", end="")
        sys.stdout.flush()
        packet = bytes([0x8e, 0xc0, brt, 0x3f, brt_csum, delay])
        self.write_packet(packet)
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer
        response = self.read_packet()
        if response[0] != 0x84:
            raise StcProtocolException("incorrect magic in handshake packet")

        print("done")

    def erase_flash(self, erase_size, flash_size):
        """Erase the MCU's flash memory.

        Erase the flash memory with a block-erase command.
        """

        blks = ((erase_size + 511) // 512) * 2
        size = ((flash_size + 511) // 512) * 2
        print("Erasing %d blocks: " % blks, end="")
        sys.stdout.flush()
        packet = bytes([0x84, 0xff, 0x00, blks, 0x00, 0x00, size,
                        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                        0x00, 0x00, 0x00, 0x00, 0x00])
        for i in range(0x80, self.ERASE_COUNTDOWN, -1): packet += bytes([i])
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x00:
            raise StcProtocolException("incorrect magic in erase packet")
        print("done")

        # UID, only sent with this packet by some BSLs
        if len(response) >= 8:
            self.uid = response[1:8]

    def program_flash(self, data):
        """Program the MCU's flash memory.

        Write data into flash memory, using the PROGRAM_BLOCKSIZE
        as the block size (depends on MCU's RAM size).
        """

        for i in range(0, len(data), self.PROGRAM_BLOCKSIZE):
            packet = bytes(3)
            packet += struct.pack(">H", i)
            packet += struct.pack(">H", self.PROGRAM_BLOCKSIZE)
            packet += data[i:i+self.PROGRAM_BLOCKSIZE]
            while len(packet) < self.PROGRAM_BLOCKSIZE + 7: packet += b"\x00"
            self.write_packet(packet)
            response = self.read_packet()
            if response[0] != 0x00:
                raise StcProtocolException("incorrect magic in write packet")
            self.progress_cb(i, self.PROGRAM_BLOCKSIZE, len(data))
        self.progress_cb(len(data), self.PROGRAM_BLOCKSIZE, len(data))

        print("Finishing write: ", end="")
        sys.stdout.flush()
        packet = bytes([0x69, 0x00, 0x00, 0x36, 0x01])
        packet += struct.pack(">H", self.mcu_magic)
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x8d:
            raise StcProtocolException("incorrect magic in finish packet")
        print("done")


class Stc12Protocol(Stc12OptionsMixIn, Stc12BaseProtocol):
    """STC 10/11/12 series protocol handler"""

    def __init__(self, port, handshake, baud):
        Stc12BaseProtocol.__init__(self, port, handshake, baud)


class Stc12BProtocol(Stc12AOptionsMixIn, Stc12BaseProtocol):
    """STC 10/11/12 variant protocol handler"""

    def __init__(self, port, handshake, baud):
        Stc12BaseProtocol.__init__(self, port, handshake, baud)


class Stc15AProtocol(Stc12Protocol):
    """Protocol handler for STC 15 series"""

    ERASE_COUNTDOWN = 0x5e
    PROGRAM_BLOCKSIZE = 64

    def __init__(self, port, handshake, baud, trim):
        Stc12Protocol.__init__(self, port, handshake, baud)

        self.trim_frequency = trim
        self.trim_data = None
        self.frequency_counter = 0

    def initialize_options(self, status_packet):
        """Initialize options"""

        if len(status_packet) < 37:
            raise StcProtocolException("invalid options in status packet")

        # create option state
        self.options = Stc15AOption(status_packet[23:36])
        self.options.print()

    def get_status_packet(self):
        """Read and decode status packet"""

        status_packet = self.read_packet()
        if status_packet[0] == 0x80:
            # need to re-ack
            packet = bytes([0x80])
            self.write_packet(packet)
            self.pulse()
            status_packet = self.read_packet()
        if status_packet[0] != 0x50:
            raise StcProtocolException("incorrect magic in status packet")
        return status_packet

    def initialize_status(self, status_packet):
        """Decode status packet and store basic MCU info"""

        freq_counter = 0
        for i in range(4):
            freq_counter += struct.unpack(">H", status_packet[1+2*i:3+2*i])[0]
        freq_counter /= 4.0
        self.mcu_clock_hz = (self.baud_handshake * freq_counter * 12.0) / 7.0

        bl_version, bl_stepping = struct.unpack("BB", status_packet[17:19])
        self.mcu_bsl_version = "%d.%d%s" % (bl_version >> 4, bl_version & 0x0f,
                                            chr(bl_stepping))

        self.trim_data = status_packet[51:58]
        self.freq_counter = freq_counter

    def get_trim_sequence(self, frequency):
        """Return frequency-specific coarse trim sequence"""

        packet = bytes()
        if frequency < 7.5E6:
            packet += bytes([0x18, 0x00, 0x02, 0x00])
            packet += bytes([0x18, 0x80, 0x02, 0x00])
            packet += bytes([0x18, 0x80, 0x02, 0x00])
            packet += bytes([0x18, 0xff, 0x02, 0x00])
        elif frequency < 10E6:
            packet += bytes([0x18, 0x80, 0x02, 0x00])
            packet += bytes([0x18, 0xff, 0x02, 0x00])
            packet += bytes([0x58, 0x00, 0x02, 0x00])
            packet += bytes([0x58, 0xff, 0x02, 0x00])
        elif frequency < 15E6:
            packet += bytes([0x58, 0x00, 0x02, 0x00])
            packet += bytes([0x58, 0x80, 0x02, 0x00])
            packet += bytes([0x58, 0x80, 0x02, 0x00])
            packet += bytes([0x58, 0xff, 0x02, 0x00])
        elif frequency < 21E6:
            packet += bytes([0x58, 0x80, 0x02, 0x00])
            packet += bytes([0x58, 0xff, 0x02, 0x00])
            packet += bytes([0x98, 0x00, 0x02, 0x00])
            packet += bytes([0x98, 0x80, 0x02, 0x00])
        elif frequency < 31E6:
            packet += bytes([0x98, 0x00, 0x02, 0x00])
            packet += bytes([0x98, 0x80, 0x02, 0x00])
            packet += bytes([0x98, 0x80, 0x02, 0x00])
            packet += bytes([0x98, 0xff, 0x02, 0x00])
        else:
            packet += bytes([0xd8, 0x00, 0x02, 0x00])
            packet += bytes([0xd8, 0x80, 0x02, 0x00])
            packet += bytes([0xd8, 0x80, 0x02, 0x00])
            packet += bytes([0xd8, 0xb4, 0x02, 0x00])

        return packet

    def handshake(self):
        """Initiate and do the frequency adjustment and baudrate
        switch handshake.

        This rather complicated handshake trims the MCU's calibrated RC
        frequency and switches the baud rate at the same time.

        Flash programming uses a fixed frequency and that frequency is
        calibrated along with the frequency specified by the user.
        """

        user_speed = self.trim_frequency
        if user_speed <= 0:
            user_speed = self.mcu_clock_hz
        program_speed = 22118400

        user_count = int(self.freq_counter * (user_speed / self.mcu_clock_hz))
        program_count = int(self.freq_counter * (program_speed / self.mcu_clock_hz))

        # Initiate handshake
        print("Trimming frequency: ", end="")
        sys.stdout.flush()
        packet = bytes([0x50, 0x00, 0x00, 0x36, 0x01])
        packet += struct.pack(">H", self.mcu_magic)
        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x8f:
            raise StcProtocolException("incorrect magic in handshake packet")

        # trim challenge-response, first round
        packet = bytes([0x65])
        packet += self.trim_data
        packet += bytes([0xff, 0xff, 0x06, 0x06])
        # add trim challenges for target frequency
        packet += self.get_trim_sequence(user_speed)
        # add trim challenge for program frequency
        packet += bytes([0x98, 0x00, 0x02, 0x00])
        packet += bytes([0x98, 0x80, 0x02, 0x00])
        self.write_packet(packet)
        self.pulse(timeout=1.0)
        response = self.read_packet()
        if len(response) < 36 or response[0] != 0x65:
            raise StcProtocolException("incorrect magic in handshake packet")

        # determine programming speed trim value
        target_trim_a, target_count_a = struct.unpack(">HH", response[28:32])
        target_trim_b, target_count_b = struct.unpack(">HH", response[32:36])
        if target_count_a == target_count_b:
            raise StcProtocolException("frequency trimming failed")
        m = (target_trim_b - target_trim_a) / (target_count_b - target_count_a)
        n = target_trim_a - m * target_count_a
        program_trim = round(m * program_count + n)
        if program_trim > 65535 or program_trim < 0:
            raise StcProtocolException("frequency trimming failed")

        # determine trim trials for second round
        trim_a, count_a = struct.unpack(">HH", response[12:16])
        trim_b, count_b = struct.unpack(">HH", response[16:20])
        trim_c, count_c = struct.unpack(">HH", response[20:24])
        trim_d, count_d = struct.unpack(">HH", response[24:28])
        # select suitable coarse trim range
        if count_c <= user_count and count_d >= user_count:
            target_trim_a = trim_c
            target_trim_b = trim_d
            target_count_a = count_c
            target_count_b = count_d
        else:
            target_trim_a = trim_a
            target_trim_b = trim_b
            target_count_a = count_a
            target_count_b = count_b
        # linear interpolate to find range to try next
        if target_count_a == target_count_b:
            raise StcProtocolException("frequency trimming failed")
        m = (target_trim_b - target_trim_a) / (target_count_b - target_count_a)
        n = target_trim_a - m * target_count_a
        target_trim = round(m * user_count + n)
        target_trim_start = min(max(target_trim - 5, target_trim_a), target_trim_b)
        if target_trim_start + 11 > 65535 or target_trim_start < 0:
            raise StcProtocolException("frequency trimming failed")

        # trim challenge-response, second round
        packet = bytes([0x65])
        packet += self.trim_data
        packet += bytes([0xff, 0xff, 0x06, 0x0B])
        for i in range(11):
            packet += struct.pack(">H", target_trim_start + i)
            packet += bytes([0x02, 0x00])
        self.write_packet(packet)
        self.pulse(timeout=1.0)
        response = self.read_packet()
        if len(response) < 56 or response[0] != 0x65:
            raise StcProtocolException("incorrect magic in handshake packet")

        # determine best trim value
        best_trim = 0
        best_count = 65535
        for i in range(11):
            trim, count = struct.unpack(">HH", response[12+4*i:16+4*i])
            if abs(count - user_count) < abs(best_count - user_count):
                best_trim = trim
                best_count = count
        final_freq = (best_count / self.freq_counter) * self.mcu_clock_hz
        print("%.03f MHz" % (final_freq / 1E6))
        self.options.set_trim(best_trim)

        # finally, switch baudrate
        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        iap_wait = self.get_iap_delay(program_speed)
        packet = bytes([0x8e])
        packet += struct.pack(">H", program_trim)
        packet += struct.pack(">B", 230400 // self.baud_transfer)
        packet += bytes([0xa1, 0x64, 0xb8, 0x00, iap_wait, 0x20, 0xff, 0x00])
        self.write_packet(packet)
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer
        response = self.read_packet()
        if response[0] != 0x84:
            raise StcProtocolException("incorrect magic in handshake packet")
        print("done")

    def program_options(self):
        print("Setting options: ", end="")
        sys.stdout.flush()
        msr = self.options.get_msr()
        packet = bytes([0x8d])
        packet += msr
        packet += bytes([0xff, 0xff, 0xff, 0xff, 0xff, 0xff])

        self.write_packet(packet)
        response = self.read_packet()
        if response[0] != 0x50:
            raise StcProtocolException("incorrect magic in option packet")
        print("done")

        print("Target UID: %s" % Utils.hexstr(self.uid))


class Stc15Protocol(Stc15AProtocol):
    """Protocol handler for later STC 15 series"""

    SEND_WRITE_FINISH = True
    """whether to send the legacy 0x07 write-finish packet"""

    def __init__(self, port, handshake, baud, trim):
        Stc15AProtocol.__init__(self, port, handshake, baud, trim)

        self.trim_value = None

    def initialize_options(self, status_packet):
        """Initialize options"""

        if len(status_packet) < 14:
            raise StcProtocolException("invalid options in status packet")

        # create option state
        # XXX: check how option bytes are concatenated here
        self.options = Stc15Option(status_packet[5:8] + status_packet[12:13] + status_packet[37:38])
        self.options.print()

    def initialize_status(self, status_packet):
        """Decode status packet and store basic MCU info"""

        # check bit that control internal vs. external clock source
        # get frequency either stored from calibration or from
        # frequency counter
        self.external_clock = (status_packet[7] & 0x01) == 0
        if self.external_clock:
            count, = struct.unpack(">H", status_packet[13:15])
            self.mcu_clock_hz = self.baud_handshake * count
        else:
            self.mcu_clock_hz, = struct.unpack(">I", status_packet[8:12])
            # all ones means no calibration
            # new chips are shipped without any calibration
            if self.mcu_clock_hz == 0xffffffff: self.mcu_clock_hz = 0

        # pre-calibrated trim adjust for 24 MHz, range 0x40
        self.freq_count_24 = status_packet[4]

        # wakeup timer factory value
        self.wakeup_freq, = struct.unpack(">H", status_packet[1:3])

        bl_version, bl_stepping = struct.unpack("BB", status_packet[17:19])
        bl_minor = status_packet[22] & 0x0f
        self.mcu_bsl_version = "%d.%d.%d%s" % (bl_version >> 4, bl_version & 0x0f,
                                               bl_minor, chr(bl_stepping))
        self.bsl_version = bl_version

    def print_mcu_info(self):
        """Print additional STC15 info"""

        StcBaseProtocol.print_mcu_info(self)
        print("Target wakeup frequency: %.3f KHz" %(self.wakeup_freq / 1000))

    def choose_range(self, packet, response, target_count):
        """Choose appropriate trim value mean for next round from challenge
        responses."""

        calib_data = response[2:]
        challenge_data = packet[2:]
        calib_len = response[1]
        if len(calib_data) < 2 * calib_len:
            raise StcProtocolException("range calibration data missing")

        for i in range(calib_len - 1):
            count_a, count_b = struct.unpack(">HH", calib_data[2*i:2*i+4])
            trim_a, trim_b, trim_range = struct.unpack(">BxBB", challenge_data[2*i:2*i+4])
            if ((count_a <= target_count and count_b >= target_count) or
                    (count_b <= target_count and count_a >= target_count)):
                m = (trim_b - trim_a) / (count_b - count_a)
                n = trim_a - m * count_a
                target_trim = round(m * target_count + n)
                if target_trim > 65536 or target_trim < 0:
                    raise StcProtocolException("frequency trimming failed")
                return (target_trim, trim_range)

        return None

    def choose_trim(self, packet, response, target_count):
        """Choose best trim for given target count from challenge
        responses."""

        calib_data = response[2:]
        challenge_data = packet[2:]
        calib_len = response[1]
        if len(calib_data) < 2 * calib_len:
            raise StcProtocolException("trim calibration data missing")

        best = None
        best_count = sys.maxsize
        for i in range(calib_len):
            count, = struct.unpack(">H", calib_data[2*i:2*i+2])
            trim_adj, trim_range = struct.unpack(">BB", challenge_data[2*i:2*i+2])
            if abs(count - target_count) < best_count:
                best_count = abs(count - target_count)
                best = (trim_adj, trim_range), count

        if not best:
            raise StcProtocolException("frequency trimming failed")

        return best

    def calibrate(self):
        """Calibrate selected user frequency and the high-speed program
        frequency and switch to selected baudrate."""

        # handle uncalibrated chips
        if self.mcu_clock_hz == 0 and self.trim_frequency <= 0:
            raise StcProtocolException("uncalibrated, please provide a trim value")

        # determine target counters
        user_speed = self.trim_frequency
        if user_speed <= 0: user_speed = self.mcu_clock_hz
        program_speed = 22118400
        target_user_count = round(user_speed / (self.baud_handshake/2))
        target_prog_count = round(program_speed / (self.baud_handshake/2))

        # calibration, round 1
        print("Trimming frequency: ", end="")
        sys.stdout.flush()
        packet = bytes([0x00])
        packet += struct.pack(">B", 12)
        packet += bytes([0x00, 0xc0, 0x80, 0xc0, 0xff, 0xc0])
        packet += bytes([0x00, 0x80, 0x80, 0x80, 0xff, 0x80])
        packet += bytes([0x00, 0x40, 0x80, 0x40, 0xff, 0x40])
        packet += bytes([0x00, 0x00, 0x80, 0x00, 0xc0, 0x00])
        self.write_packet(packet)
        self.pulse(b"\xfe", timeout=1.0)
        response = self.read_packet()
        if len(response) < 2 or response[0] != 0x00:
            raise StcProtocolException("incorrect magic in handshake packet")

        # select ranges and trim values
        user_trim = self.choose_range(packet, response, target_user_count)
        prog_trim = self.choose_range(packet, response, target_prog_count)
        if user_trim is None or prog_trim is None:
            raise StcProtocolException("frequency trimming unsuccessful")

        # calibration, round 2
        packet = bytes([0x00])
        packet += struct.pack(">B", 12)
        for i in range(user_trim[0] - 3, user_trim[0] + 3):
            packet += bytes([i & 0xff, user_trim[1]])
        for i in range(prog_trim[0] - 3, prog_trim[0] + 3):
            packet += bytes([i & 0xff, prog_trim[1]])
        self.write_packet(packet)
        self.pulse(b"\xfe", timeout=1.0)
        response = self.read_packet()
        if len(response) < 2 or response[0] != 0x00:
            raise StcProtocolException("incorrect magic in handshake packet")

        # select final values
        user_trim, user_count = self.choose_trim(packet, response, target_user_count)
        prog_trim, _ = self.choose_trim(packet, response, target_prog_count)
        self.trim_value = user_trim
        self.trim_frequency = round(user_count * (self.baud_handshake / 2))
        print("%.03f MHz" % (self.trim_frequency / 1E6))

        # switch to programming frequency
        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        packet = bytes([0x01])
        packet += bytes(prog_trim)
        # XXX: baud rate calculation is different between MCUs with and without
        # hardware UART. Only one family of models seems to lack a hardware
        # UART, and we can isolate those with a check on the magic.
        # This is a bit of a hack, but it works.
        if (self.mcu_magic >> 8) == 0xf2:
            packet += struct.pack(">H", int(65536 - program_speed / self.baud_transfer))
            packet += struct.pack(">H", int(65536 - program_speed / 2 * 3 / self.baud_transfer))
        else:
            packet += struct.pack(">H", int(65536 - program_speed / (self.baud_transfer * 4)))
            packet += bytes(reversed(user_trim))
        iap_wait = self.get_iap_delay(program_speed)
        packet += bytes([iap_wait])
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) < 1 or response[0] != 0x01:
            raise StcProtocolException("incorrect magic in handshake packet")
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer

    def switch_baud_ext(self):
        """Switch baudrate using external clock source"""

        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        packet = bytes([0x01])
        packet += bytes([self.freq_count_24, 0x40])
        bauds = int(65536 - self.mcu_clock_hz / self.baud_transfer / 4)
        if bauds >= 65536:
            raise StcProtocolException("baudrate adjustment failed")
        packet += struct.pack(">H", bauds)
        iap_wait = self.get_iap_delay(self.mcu_clock_hz)
        packet += bytes([0x00, 0x00, iap_wait])
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) < 1 or response[0] != 0x01:
            raise StcProtocolException("incorrect magic in handshake packet")
        time.sleep(0.1)
        self.ser.baudrate = self.baud_transfer

        # for switching back to RC, program factory values
        self.trim_value = (self.freq_count_24, 0x40)
        self.trim_frequency = int(24E6)

    def handshake(self):
        """Do the handshake to calibrate frequencies and switch to
        programming baudrate. Complicated by the fact that programming
        can also use the external clock."""

        # external clock needs special handling
        if self.external_clock:
            self.switch_baud_ext()
        else:
            self.calibrate()

        # test/prepare
        packet = bytes([0x05])
        if self.bsl_version >= 0x72:
            packet += bytes([0x00, 0x00, 0x5a, 0xa5])
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) == 1 and response[0] == 0x0f:
            raise StcProtocolException("MCU is locked")
        if len(response) < 1 or response[0] != 0x05:
            raise StcProtocolException("incorrect magic in handshake packet")

        print("done")

    def erase_flash(self, erase_size, flash_size):
        """Erase the MCU's flash memory.

        Erase the flash memory with a block-erase command.
        Note that this protocol always seems to erase everything.
        """

        print("Erasing flash: ", end="")
        sys.stdout.flush()
        packet = bytes([0x03])
        if erase_size <= flash_size:
           # erase flash only
           packet += bytes([0x00])
        else:
           # erase flash and eeprom
           packet += bytes([0x01])
        if self.bsl_version >= 0x72:
            packet += bytes([0x00, 0x5a, 0xa5])
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) < 1 or response[0] != 0x03:
            raise StcProtocolException("incorrect magic in handshake packet")
        print("done")

        if len(response) >= 8:
            self.uid = response[1:8]

        # we should have a UID at this point
        if not self.uid:
            raise StcProtocolException("UID is missing")

    def program_flash(self, data):
        """Program the MCU's flash memory."""

        for i in range(0, len(data), self.PROGRAM_BLOCKSIZE):
            command = 0x22 if i == 0 else 0x02
            if self.bsl_version >= 0x75:
                # FUN_00441c90 BSL>=0x75 32-bit address header:
                # [cmd, addr[15:8], addr[7:0], addr[31:24], addr[23:16]]
                packet = bytes([command, (i >> 8) & 0xff, i & 0xff,
                                (i >> 24) & 0xff, (i >> 16) & 0xff])
            elif self.bsl_version >= 0x72:
                packet = bytes([command])
                packet += struct.pack(">H", i)
                packet += bytes([0x5a, 0xa5])
            else:
                packet = bytes([command])
                packet += struct.pack(">H", i)
            packet += data[i:i+self.PROGRAM_BLOCKSIZE]
            while len(packet) < self.PROGRAM_BLOCKSIZE + 3: packet += b"\x00"
            self.write_packet(packet)
            response = self.read_packet()
            if len(response) < 2 or response[0] != 0x02 or response[1] != 0x54:
                raise StcProtocolException("incorrect magic in write packet")
            self.progress_cb(i, self.PROGRAM_BLOCKSIZE, len(data))
        self.progress_cb(len(data), self.PROGRAM_BLOCKSIZE, len(data))

        # BSL 7.2+ needs a write finish packet according to dumps.
        # STC-ISP v6.96S does not send it for the STC8D/STC8G/STC8H
        # families; those override this flag below.
        if self.SEND_WRITE_FINISH and self.bsl_version >= 0x72:
            print("Finishing write: ", end="")
            sys.stdout.flush()
            packet = bytes([0x07, 0x00, 0x00, 0x5a, 0xa5])
            self.write_packet(packet)
            response = self.read_packet()
            if len(response) < 2 or response[0] != 0x07 or response[1] != 0x54:
                raise StcProtocolException("incorrect magic in finish packet")
            print("done")

    def build_options(self):
        """Build a 64 byte packet of option data from the current
        configuration."""

        msr = self.options.get_msr()
        packet = bytes([0xff] * 23)
        packet += bytes([(self.trim_frequency >> 24) & 0xff,
                         0xff,
                         (self.trim_frequency >> 16) & 0xff,
                         0xff,
                         (self.trim_frequency >> 8) & 0xff,
                         0xff,
                         (self.trim_frequency >> 0) & 0xff,
                         0xff])
        packet += bytes([msr[3]])
        packet += bytes([0xff] * 23)
        if len(msr) > 4:
            packet += bytes([msr[4]])
        else:
            packet += bytes([0xff])
        packet += bytes([0xff] * 3)
        packet += bytes([self.trim_value[0], self.trim_value[1] + 0x3f])
        packet += msr[0:3]
        return packet

    def program_options(self):
        print("Setting options: ", end="")
        sys.stdout.flush()

        packet = bytes([0x04, 0x00, 0x00])
        if self.bsl_version >= 0x72:
            packet += bytes([0x5a, 0xa5])
        packet += self.build_options()
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) < 2 or response[0] != 0x04 or response[1] != 0x54:
            raise StcProtocolException("incorrect magic in option packet")
        print("done")

        print("Target UID: %s" % Utils.hexstr(self.uid))


class StcUsb15Protocol(Stc15Protocol):
    """USB should use large blocks"""
    PROGRAM_BLOCKSIZE = 128

    """VID of STC devices"""
    USB_VID = 0x5354

    """PID of STC devices"""
    USB_PID = 0x4312

    def __init__(self):
        # XXX: this is really ugly!
        Stc15Protocol.__init__(self, "", 0, 0, 0)
        self.dev = None

    def dump_packet(self, data, request=0, value=0, index=0, receive=True):
        if self.debug:
            print("%s bRequest=%02X wValue=%04X wIndex=%04X data: %s" %
                  (("<-" if receive else "->"), request, value, index,
                   Utils.hexstr(data, " ")), file=sys.stderr)

    def read_packet(self):
        """Read a packet from the MCU"""

        dev2host = usb.util.CTRL_TYPE_VENDOR | usb.util.CTRL_RECIPIENT_DEVICE | usb.util.CTRL_IN
        packet = self.dev.ctrl_transfer(dev2host, 0, 0, 0, 132).tobytes()
        if len(packet) < 5 or packet[0] != 0x46 or packet[1] != 0xb9:
            self.dump_packet(packet)
            raise StcFramingException("incorrect frame start")

        data_len = packet[2]
        if (data_len) > len(packet) + 3:
            self.dump_packet(packet)
            raise StcFramingException("frame length mismatch")

        data = packet[2:-1]
        csum = functools.reduce(lambda x, y: x - y, data, 0) & 0xff
        if csum != packet[-1]:
            self.dump_packet(packet)
            raise StcFramingException("frame checksum mismatch")

        self.dump_packet(packet, receive=True)
        return packet[3:3+data_len]

    def write_packet(self, request, value=0, index=0, data=bytes([0])):
        """Write USB control packet"""

        # Control transfers are maximum of 8 bytes each, and every
        # invidual partial transfer is checksummed individually.
        i = 0
        chunks = bytes()
        while i < len(data):
            c = data[i:i+7]
            csum = functools.reduce(lambda x, y: x - y, c, 0) & 0xff
            chunks += c + bytes([csum])
            i += 7

        self.dump_packet(chunks, request, value, index, receive=False)
        host2dev = usb.util.CTRL_TYPE_VENDOR | usb.util.CTRL_RECIPIENT_DEVICE | usb.util.CTRL_OUT
        self.dev.ctrl_transfer(host2dev, request, value, index, chunks)

    def connect(self, autoreset=False, resetcmd=False, resetpin=False):
        """Connect to USB device and read info packet"""

        # USB support is optional. Provide an error if pyusb is not available.
        if not _usb_available:
            raise StcProtocolException(
                "USB support not available. " +
                "pyusb is not installed or not working correctly.")

        print("Waiting for MCU, please cycle power: ", end="")
        sys.stdout.flush()

        self.status_packet = None
        while not self.status_packet:
            try:
                self.dev = usb.core.find(idVendor=self.USB_VID, idProduct=self.USB_PID)
                if self.dev:
                    self.dev.set_configuration()
                    self.status_packet = self.read_packet()
                    if len(self.status_packet) < 38:
                        self.status_packet = None
                        raise StcFramingException
                else: raise StcFramingException
            except StcFramingException:
                time.sleep(0.5)
            except usb.core.USBError as err:
                if err.errno == errno.EACCES:
                    raise IOError(err.strerror)

        self.initialize_model()
        print("done")

    def handshake(self):
        print("Initializing: ", end="")
        sys.stdout.flush()

        # handshake
        self.write_packet(0x01, 0, 0, bytes([0x03]))
        response = self.read_packet()
        if response[0] != 0x01:
            raise StcProtocolException("incorrect magic in handshake packet")

        # enable/unlock MCU
        self.write_packet(0x05, 0xa55a, 0)
        response = self.read_packet()
        if response[0] == 0x0f:
            raise StcProtocolException("MCU is locked")
        if response[0] != 0x05:
            raise StcProtocolException("incorrect magic in handshake packet")

        print("done")

    def erase_flash(self, code, eeprom):
        print("Erasing flash: ", end="")
        sys.stdout.flush()
        self.write_packet(0x03, 0xa55a, 0)
        # XXX: better way to detect MCU has finished
        time.sleep(2)
        packet = self.read_packet()
        if packet[0] != 0x03:
            raise StcProtocolException("incorrect magic in erase packet")
        self.uid = packet[1:8]
        print("done")

    def program_flash(self, data):
        """Program the MCU's flash memory."""

        for i in range(0, len(data), self.PROGRAM_BLOCKSIZE):
            packet = data[i:i+self.PROGRAM_BLOCKSIZE]
            while len(packet) < self.PROGRAM_BLOCKSIZE: packet += b"\x00"
            self.write_packet(0x22 if i == 0 else 0x02, 0xa55a, i, packet)
            # XXX: better way to detect MCU has finished
            time.sleep(0.1)
            response = self.read_packet()
            if response[0] != 0x02 or response[1] != 0x54:
                raise StcProtocolException("incorrect magic in write packet")
            self.progress_cb(i, self.PROGRAM_BLOCKSIZE, len(data))
        self.progress_cb(len(data), self.PROGRAM_BLOCKSIZE, len(data))

    def program_options(self):
        print("Setting options: ", end="")
        sys.stdout.flush()

        # always use 24 MHz pre-tuned value for now
        self.trim_value = (self.freq_count_24, 0x40)
        self.trim_frequency = int(24E6)

        packet = self.build_options()
        self.write_packet(0x04, 0xa55a, 0, packet)
        # XXX: better way to detect MCU has finished
        time.sleep(0.5)
        response = self.read_packet()
        if response[0] != 0x04 or response[1] != 0x54:
            raise StcProtocolException("incorrect magic in option packet")
        print("done")

        print("Target UID: %s" % Utils.hexstr(self.uid))

    def disconnect(self):
        if self.dev:
            self.write_packet(0xff)
            print("Disconnected!")


class Stc8Protocol(Stc15Protocol):
    """Protocol handler for STC8 series"""

    # FUN_00441c90 in STC-ISP v6.96S ends after data blocks; the legacy
    # 0x07 write-finish packet is only used by older protocol handlers.
    SEND_WRITE_FINISH = False

    def __init__(self, port, handshake, baud, trim):
        Stc15Protocol.__init__(self, port, handshake, baud, trim)
        self.trim_divider = None
        self.reference_voltage = None
        self.mfg_date = ()
        self.bsl_minor = 0
        # 24 MHz programming-clock reference measured by the MCU.  The
        # official tool derives this from status bytes 13/14 multiplied by
        # the handshake baudrate (see FUN_004447e0/FUN_00444ca0).
        self.program_clock_hz = 24000000

    def initialize_options(self, status_packet):
        """Initialize options"""
        if len(status_packet) < 17:
            raise StcProtocolException("invalid options in status packet")

        # create option state
        if layout_for_magic(self.model.magic):
            self.options = Stc8xOption(
                status_packet, self.model.magic,
                bsl_version=getattr(self, "bsl_version", 0x74),
                model=self.model)
        else:
            self.options = Stc8Option(status_packet[9:12] + status_packet[15:17])
        self.options.print()

    def initialize_status(self, packet):
        """Decode status packet and store basic MCU info"""

        if len(packet) < 40:
            raise StcProtocolException("invalid status packet")

        self.mcu_clock_hz, = struct.unpack(">I", packet[1:5])
        self.external_clock = False
        # all ones means no calibration
        # new chips are shipped without any calibration
        # XXX: somehow check if that still holds
        if self.mcu_clock_hz == 0xffffffff: self.mcu_clock_hz = 0

        # wakeup timer factory value
        self.wakeup_freq, = struct.unpack(">H", packet[23:25])
        self.reference_voltage, = struct.unpack(">H", packet[35:37])
        self.mfg_date = (
            2000 + Utils.decode_packed_bcd(packet[37]),
            Utils.decode_packed_bcd(packet[38]),
            Utils.decode_packed_bcd(packet[39])
        )

        # The programming clock reference is reported as a 16-bit
        # count at the handshake baudrate in status bytes 13/14.
        if len(packet) >= 15:
            clock_count, = struct.unpack(">H", packet[13:15])
            if clock_count:
                self.program_clock_hz = clock_count * self.baud_handshake

        bl_version, bl_stepping = struct.unpack("BB", packet[17:19])
        bl_minor = packet[22] & 0x0f
        # Official FUN_0043cc40 stores the full status byte 22 into
        # this+0x17c; that value is used by the BSL feature checks.
        self.bsl_minor = packet[22]
        self.mcu_bsl_version = "%d.%d.%d%s" % (bl_version >> 4, bl_version & 0x0f,
                                               bl_minor, chr(bl_stepping))
        self.bsl_version = bl_version

    def print_mcu_info(self):
        """Print additional STC8 info"""
        super().print_mcu_info()
        print("Target ref. voltage: %d mV" % self.reference_voltage)
        print("Target mfg. date: %04d-%02d-%02d" % self.mfg_date)

    def set_option(self, name, value):
        super().set_option(name, value)

    def _old_erase_bsl(self):
        """Match the BSL check in FUN_00441320 for old erase semantics."""
        return (self.bsl_version < 0x73 or
                (self.bsl_version == 0x73 and self.bsl_minor < 0x0d) or
                (self.bsl_version == 0x74 and self.bsl_minor < 3))

    @staticmethod
    def _extra_erase_blocks(size, reference):
        if size <= reference:
            return 0
        return ((size - reference) + 0x1ff) >> 9

    def _erase_arguments(self, erase_size):
        """Return the two erase argument bytes from FUN_00441320."""
        size = (len(self.code_data) if self.code_data is not None
                else erase_size)
        arg1 = 0
        arg2 = 0
        if self._old_erase_bsl():
            extra = self._extra_erase_blocks(size, self.model.code)
            arg1 = extra & 0xff
        else:
            category = category_for_magic(self.model.magic)
            if category in (0x4c, 0x59):
                if self.code_data is not None:
                    leading_ff = (len(self.code_data) -
                                  len(self.code_data.lstrip(b"\xff")))
                else:
                    leading_ff = 0
                pages = (leading_ff & 0xfffe00) >> 8
                arg1 = (pages >> 8) & 0xff
                arg2 = pages & 0xff
            else:
                status = getattr(self, "status_packet", None)
                if status is not None and len(status) > 16:
                    code_ref = (status[16] & 0xfe) * 0x100
                else:
                    code_ref = self.model.code
                extra = self._extra_erase_blocks(size, code_ref)
                arg1 = extra & 0xff
        return arg1, arg2

    def erase_flash(self, erase_size, flash_size):
        """Erase the MCU's flash memory using FUN_00441320 arguments."""
        print("Erasing flash: ", end="")
        sys.stdout.flush()

        arg1, arg2 = self._erase_arguments(erase_size)
        if self.bsl_version >= 0x72:
            packet = bytes([0x03, arg1, arg2, 0x5a, 0xa5])
        else:
            packet = bytes([0x03, arg1])
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) < 1 or response[0] != 0x03:
            raise StcProtocolException("incorrect magic in erase packet")
        print("done")

        if len(response) >= 8:
            self.uid = response[1:8]
        if not self.uid:
            raise StcProtocolException("UID is missing")

    def program_flash(self, data):
        """Program flash using the FUN_00441c90 command/header layout."""
        category = category_for_magic(self.model.magic)
        for i in range(0, len(data), self.PROGRAM_BLOCKSIZE):
            block = data[i:i + self.PROGRAM_BLOCKSIZE]
            if self.bsl_version >= 0x72 and all(b == 0xff for b in block):
                self.progress_cb(i, self.PROGRAM_BLOCKSIZE, len(data))
                continue

            command = 0x02
            if i == 0:
                command |= 0x20
            else:
                command &= ~0x20
            if category in (0x4c, 0x59) and i < 0x10000:
                command |= 0x10
            else:
                command &= ~0x10

            if self.bsl_version >= 0x75:
                header = bytes([command,
                                (i >> 8) & 0xff, i & 0xff,
                                (i >> 24) & 0xff, (i >> 16) & 0xff])
            elif self.bsl_version >= 0x72:
                header = bytes([command,
                                (i >> 8) & 0xff, i & 0xff, 0x5a, 0xa5])
            else:
                header = bytes([command, (i >> 8) & 0xff, i & 0xff])
            packet = header + block
            needed = self.PROGRAM_BLOCKSIZE + len(header)
            if len(packet) < needed:
                packet += b"\x00" * (needed - len(packet))
            self.write_packet(packet)
            response = self.read_packet()
            if len(response) < 2 or response[0] != 0x02 or response[1] != 0x54:
                raise StcProtocolException("incorrect magic in write packet")
            self.progress_cb(i, self.PROGRAM_BLOCKSIZE, len(data))
        self.progress_cb(len(data), self.PROGRAM_BLOCKSIZE, len(data))

    def _iap_delay(self, clock_hz):
        """FUN_0043c1f0 IAP wait byte for the current model category."""
        category = category_for_magic(self.model.magic)
        if category >= 0x35:
            value = (int(clock_hz) + 0x7a120) // 1000000
            if value >= 0x3f:
                value = 0x3f
            return value | 0x80
        return self.get_iap_delay(clock_hz)

    def calibrate(self):
        """Calibrate user clock and switch baudrate (FUN_0043ed40).

        The classic STC8A/STC8F families (categories 0x2d..0x34) use a
        2-count coarse round followed by the 3-trim x 4-subrange refinement.
        """
        if self.mcu_clock_hz == 0 and self.trim_frequency <= 0:
            raise StcProtocolException("uncalibrated, please provide a trim value")

        user_speed = self.trim_frequency
        if user_speed <= 0:
            user_speed = self.mcu_clock_hz
        target = int(round(user_speed))
        category = category_for_magic(self.model.magic)

        print("Target frequency: ", end="")
        sys.stdout.flush()
        packet = bytes([0x00, 0x02, 0x00, 0x00, 0x80, 0x00])
        self.write_packet(packet)
        self.pulse(b"\xfe", timeout=1.0)
        response = self.read_packet()
        if len(response) < 6 or response[0] != 0x00:
            raise StcProtocolException("incorrect magic in handshake packet")
        raw = struct.unpack(">2H", response[2:6])
        freqs = [int((count * self.baud_handshake) // 2) for count in raw]

        double_counts = False
        if category in (0x33, 0x34) and freqs[1] < 18000000:
            freqs = [value * 2 for value in freqs]
            double_counts = True

        low, high = freqs[0], freqs[1]
        divider = 1
        scaled_target = target
        while low > scaled_target and divider < 0x40:
            divider += 1
            scaled_target += target

        center = 0
        if low <= scaled_target:
            if high > low:
                step = max(1, (high - low) >> 7)
                center = (scaled_target - low) // step
                if center > 0xff:
                    center = 0xff
        if divider >= 0x10:
            divider = 0x0f
        center = max(1, min(0xfe, center))

        attempts = 0
        while True:
            packet = bytearray([0x00, 0x0c])
            for adjust in ((center - 1) & 0xff, center, (center + 1) & 0xff):
                for trim_range in range(4):
                    packet += bytes([adjust, trim_range])
            packet = bytes(packet)
            self.write_packet(packet)
            self.pulse(b"\xfe", timeout=1.0)
            response = self.read_packet()
            if len(response) < 26 or response[0] != 0x00:
                raise StcProtocolException("incorrect magic in handshake packet")
            raw = struct.unpack(">12H", response[2:26])
            freqs = [int((count * self.baud_handshake) // 2) for count in raw]
            if double_counts:
                freqs = [value * 2 for value in freqs]
            attempts += 1
            if attempts > 5:
                break
            scaled_target = target * divider
            if freqs[11] < scaled_target:
                if center >= 0xfe:
                    break
                center += 2
            elif scaled_target < freqs[0]:
                if center <= 1:
                    break
                center -= 2
            else:
                break
            center = max(1, min(0xfe, center))

        scaled_target = target * divider
        best = 0
        best_diff = abs(freqs[0] - scaled_target)
        for index, value in enumerate(freqs[1:], 1):
            diff = abs(value - scaled_target)
            if diff < best_diff:
                best, best_diff = index, diff
        if double_counts and divider < 2:
            divider = 2
        self.trim_value = (packet[2 + 2 * best],
                           packet[3 + 2 * best] & 0x03)
        self.trim_frequency = freqs[best] // divider
        self.trim_divider = divider
        print("Target %.03f MHz" % (target / 1E6))
        print("Adjusted frequency: %.03f MHz(%.03f%%)" % (
            self.trim_frequency / 1E6,
            (self.trim_frequency * 100 / target - 100)))

        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        last_packet = packet
        packet = self._baud_switch_packet(last_packet)
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) < 1 or response[0] != 0x01:
            raise StcProtocolException("incorrect magic in handshake packet")
        self.ser.baudrate = self.baud_transfer

    def _baud_switch_packet(self, last_calibration_packet):
        """Build the 0x01 baud-switch packet as FUN_00440110 does.

        For all supported STC8/STC32 categories this+0x1a4 == 1, so the
        official tool only writes bytes 0..4 and 7.  Bytes 5/6 retain the
        residual bytes 5/6 from the last calibration challenge (the 26-byte
        round-2 packet).  We reproduce that wire behaviour exactly; these
        bytes are ignored by the target in this baud-generator mode.
        """
        clock = getattr(self, "program_clock_hz", 24000000) or 24000000
        bauds = self.baud_transfer * 4
        reload_value = int(clock / bauds + 0.5) & 0xffff
        packet = bytearray([0x01, 0x00, 0x00])
        packet += struct.pack(">H", (0x10000 - reload_value) & 0xffff)
        if last_calibration_packet is not None and len(last_calibration_packet) >= 7:
            packet += last_calibration_packet[5:7]
        else:
            packet += bytes([self.trim_value[1], self.trim_value[0]])
        packet += bytes([self._iap_delay(clock)])
        return bytes(packet)

    def build_options_stc8h8k64u(self):
        """Build option payload as STC-ISP v6.96S does for STC8H8K64U.

        This is a port of FUN_0044a090 (category 0x3d, flags 0x1ec2db) in
        the official STC-ISP v6.96S executable.  Defaults for the RS485
        control bytes (opt[16..18] == 0xff) reproduce the historical
        stcgal behaviour: payload[3] = payload[6] = 0, payload[1] =
        payload[7] = 0xff.
        """
        opt = self.options.get_msr()
        packet = bytearray([0xff] * 40)

        packet[1] = opt[17]
        packet[3] = ((~opt[16]) & 0x02) << 3
        packet[6] = ((~opt[16]) & 0x04) << 2
        packet[7] = opt[18]

        packet[21] = opt[10]
        packet[22] = 0  # user key length (no key support in stcgal)
        packet[24:28] = struct.pack(">I", self.trim_frequency)
        packet[28] = self.trim_value[0]
        packet[29] = self.trim_value[1]
        packet[30] = self.trim_divider

        packet[31] = opt[13]
        value = ((opt[14] | 0xec) ^ 0x02) & 0xff
        if (opt[16] & 0x01) == 0:
            value &= 0xfb
        if self.options.password_protected:
            value &= 0xf7
        packet[32] = value

        packet[34] = opt[4] | 0x20
        packet[35] = opt[5]
        packet[36] = opt[0]

        value = opt[1]
        # Early STC8H8K64U BSL versions invert the RESET pin option bit.
        if self.bsl_version < 0x74:
            value ^= 0x10
        packet[37] = value

        packet[38] = opt[2] | 0x80
        packet[39] = opt[3]
        return bytes(packet)

    def build_options(self):
        """Build a packet of option data from the current configuration."""

        if isinstance(self.options, Stc8xOption):
            return self.options.build_payload(
                self.trim_frequency, self.trim_value, self.trim_divider,
                bsl_version=getattr(self, "bsl_version", 0x74), dc=1)
        if isinstance(self.options, Stc8h8k64uOption):
            return self.build_options_stc8h8k64u()

        msr = self.options.get_msr()
        packet = 40 * bytearray([0xff])
        packet[3] = 0
        packet[6] = 0
        packet[22] = 0
        packet[24:28] = struct.pack(">I", self.trim_frequency)
        packet[28:30] = self.trim_value
        packet[30] = self.trim_divider
        packet[32] = msr[0]
        packet[36:40] = msr[1:5]
        return bytes(packet)

    def disconnect(self):
        """Disconnect from MCU"""

        # reset mcu
        packet = bytes([0xff])
        self.write_packet(packet)
        self.ser.close()
        print("Disconnected!")


class Stc8dProtocol(Stc8Protocol):
    """Protocol handler for STC8A8K64D4 series"""

    def __init__(self, port, handshake, baud, trim):
        Stc8Protocol.__init__(self, port, handshake, baud, trim)

    def set_option(self, name, value):
        super().set_option(name, value)
        if name == 'program_eeprom_split':
            split_point = Utils.to_int(value);

            if self.model.mcs251:
                """Minimum size is 1K in STC-ISP"""
                if split_point == 0 and self.model.iap:
                    split_point = 0x400;

                # CODE starts at 0xFF0000
                self.split_code = 0x10000;
                # EEPROM starts at 0xFE0000
                self.split_eeprom = split_point;
            else:
                if split_point == 0 and self.model.iap:
                    split_point = self.model.code;

                self.split_code = split_point;
                self.split_eeprom = self.model.total - self.split_code;

    @staticmethod
    def _calibration_counts(response, count, message):
        """Extract ``count`` big-endian u16 calibration counters."""
        if len(response) < 2 + 2 * count or response[0] != 0x00:
            raise StcProtocolException(message)
        return struct.unpack(">" + "H" * count,
                             response[2:2 + 2 * count])

    @staticmethod
    def _interpolate_calibration_trim(scaled_target, low, high, shift):
        """Interpolate a trim value like STC-ISP's calibration routines.

        STC-ISP divides the count difference by 2**shift (128 for the
        compact BSL<0x74 protocol and 256 for the newer protocol) and then
        divides the target offset by that step.  Clamp the result to the
        8-bit trim range.
        """
        if high <= low:
            return 0 if scaled_target <= low else 0xff
        step = max(1, (high - low) >> shift)
        value = (scaled_target - low) // step
        if value < 0:
            return 0
        if value > 0xff:
            return 0xff
        return value

    @staticmethod
    def _best_calibration_trim(freqs, scaled_target):
        """Return the index of the counter closest to the scaled target."""
        best_index = 0
        best_diff = abs(freqs[0] - scaled_target)
        for index, freq in enumerate(freqs[1:], 1):
            diff = abs(freq - scaled_target)
            if diff < best_diff:
                best_index = index
                best_diff = diff
        return best_index

    def _send_calibration_round(self, packet, epilogue_len=0):
        """Send one calibration challenge round and read its response."""
        self.write_packet(packet, epilogue_len)
        self.pulse(b"\xfe", timeout=1.0)
        response = self.read_packet()
        if len(response) < 2 or response[0] != 0x00:
            raise StcProtocolException("incorrect magic in handshake packet")
        return response

    def _calibrate_compact(self, user_speed):
        """Calibrate using FUN_0043f210 (BSL versions older than 7.4).

        The compact protocol measures two ranges (0x00 and 0x80) with
        trims 0x00/0x80 in round 1, then refines three consecutive trim
        values across four consecutive sub-ranges in round 2.
        """
        target = int(round(user_speed))
        baud = self.baud_handshake

        print("Target frequency: ", end="")
        sys.stdout.flush()
        packet = bytes([0x00, 0x05])
        packet += bytes([0x00, 0x00, 0x80, 0x00])
        packet += bytes([0x00, 0x80, 0x80, 0x80])
        packet += bytes([0xFF, 0x00])
        response = self._send_calibration_round(packet, epilogue_len=12)
        counts = self._calibration_counts(
            response, 5, "range calibration data missing")
        freqs = [count * baud for count in counts]

        # Select the coarse trim range.  The fifth (maximum) counter is
        # used to decide whether the upper 0x80 range is needed.
        trim_range = 0
        if (freqs[4] < target or
                (target < freqs[0] and freqs[4] < target * 2)):
            trim_range = 1
        low = freqs[trim_range * 2]
        high = freqs[trim_range * 2 + 1]

        # Search for a clock divider that puts the scaled target inside
        # the selected coarse range.
        divider = 1
        scaled_target = target
        while low > scaled_target and divider < 0x40:
            divider += 1
            scaled_target += target

        center = 0
        if low <= scaled_target:
            center = self._interpolate_calibration_trim(
                scaled_target, low, high, 7)

        # STC-ISP clamps the divider to 15 before programming the MCU.
        if divider >= 0x10:
            divider = 0x0f
        center = max(1, min(0xfe, center))
        range_base = 0x80 if trim_range else 0x00

        attempts = 0
        while True:
            packet = bytearray([0x00, 0x0c])
            for adjust in ((center - 1) & 0xff, center,
                           (center + 1) & 0xff):
                for subrange in range(4):
                    packet += bytes([adjust,
                                     (range_base + subrange) & 0xff])
            packet = bytes(packet)
            response = self._send_calibration_round(packet, epilogue_len=19)
            counts = self._calibration_counts(
                response, 12, "trim calibration data missing")
            freqs = [count * baud for count in counts]
            attempts += 1

            if attempts > 5:
                break
            scaled_target = target * divider
            if freqs[11] < scaled_target:
                if center >= 0xfe:
                    break
                center += 2
            elif scaled_target < freqs[0]:
                if center <= 1:
                    break
                center -= 2
            else:
                break
            center = max(1, min(0xfe, center))

        scaled_target = target * divider
        best = self._best_calibration_trim(freqs, scaled_target)
        self.trim_value = (packet[2 + 2 * best],
                           (packet[3 + 2 * best] & 0x03) + range_base)
        self.trim_frequency = freqs[best] // divider
        self.trim_divider = divider
        self._switch_reserved = bytes(packet[5:7])

    def _calibrate_modern(self, user_speed):
        """Calibrate using FUN_0043f730 (BSL versions 7.4 and newer).

        Round 1 measures four ranges 0x00/0x10/0x20/0x30 with trims
        0x00/0xff.  Round 2 refines twelve consecutive trims (center-7
        through center+4) in the selected range.
        """
        target = int(round(user_speed))
        baud = self.baud_handshake
        category = category_for_magic(self.model.magic)
        prefix = 0x10 if category == 0x54 else 0x00
        double_counts = category in (0x55, 0x59)

        print("Target frequency: ", end="")
        sys.stdout.flush()
        if category == 0x59:
            packet = bytes([prefix, 0x08,
                            0x00, 0x00, 0xFF, 0x00,
                            0x00, 0x10, 0xFF, 0x10,
                            0x00, 0x20, 0xFF, 0x20,
                            0x00, 0x20, 0xFF, 0x20])
        else:
            packet = bytes([prefix, 0x08,
                            0x00, 0x00, 0xFF, 0x00,
                            0x00, 0x10, 0xFF, 0x10,
                            0x00, 0x20, 0xFF, 0x20,
                            0x00, 0x30, 0xFF, 0x30])
        response = self._send_calibration_round(packet)
        counts = self._calibration_counts(
            response, 8, "range calibration data missing")
        freqs = [count * baud for count in counts]
        if double_counts:
            freqs = [value * 2 for value in freqs]

        # Search for a divider whose scaled target falls into one of the
        # measured ranges.  The official tool searches up to 64 and then
        # clamps the stored divider to 15.
        divider = 1
        scaled_target = target
        trim_range = 0
        center = 0
        found = False
        while True:
            c0, c1, c2, c3, c4, c5, c6, c7 = freqs
            if c0 <= scaled_target <= c1:
                trim_range = 0
                center = self._interpolate_calibration_trim(
                    scaled_target, c0, c1, 8)
                found = True
            elif c2 <= scaled_target <= c3:
                trim_range = 1
                center = self._interpolate_calibration_trim(
                    scaled_target, c2, c3, 8)
                found = True
            elif scaled_target < c4:
                pass
            elif scaled_target <= c5:
                trim_range = 2
                center = self._interpolate_calibration_trim(
                    scaled_target, c4, c5, 8)
                found = True
            elif scaled_target >= c6:
                trim_range = 3
                center = self._interpolate_calibration_trim(
                    scaled_target, c6, c7, 8)
                found = True
            elif ((freqs[7] * divider) // (divider + 1) <
                  scaled_target):
                # Gap between the upper bound of range 2 and the lower
                # bound of range 3: the official tool only accepts it
                # when the last measured range cannot cover the target.
                if c6 - scaled_target < scaled_target - c5:
                    trim_range = 3
                    center = 0
                else:
                    trim_range = 2
                    center = 0xff
                found = True

            if found or divider >= 0x40:
                break
            divider += 1
            scaled_target += target

        if not found:
            trim_range = 0
            center = 0

        if divider >= 0x10:
            divider = 0x0f
        center = max(7, min(0xfb, center))
        range_byte = (trim_range & 0x03) << 4

        attempts = 0
        while True:
            packet = bytearray([prefix, 0x0c])
            for offset in range(-7, 5):
                packet += bytes([(center + offset) & 0xff, range_byte])
            packet = bytes(packet)
            response = self._send_calibration_round(packet)
            counts = self._calibration_counts(
                response, 12, "trim calibration data missing")
            freqs = [count * baud for count in counts]
            if double_counts:
                freqs = [value * 2 for value in freqs]
            attempts += 1

            if attempts > 5:
                break
            scaled_target = target * divider
            if scaled_target > freqs[11]:
                if center >= 0xfb:
                    break
                center += 5
            elif scaled_target < freqs[0]:
                if center <= 7:
                    break
                center -= 8
            else:
                break
            center = max(7, min(0xfb, center))

        scaled_target = target * divider
        best = self._best_calibration_trim(freqs, scaled_target)
        self.trim_value = (packet[2 + 2 * best],
                           packet[3 + 2 * best])
        self.trim_frequency = freqs[best] // divider
        self.trim_divider = divider
        self._switch_reserved = bytes(packet[5:7])

    def choose_range(self, packet, response, target_count):
        """Legacy helper for selecting a coarse trim range.

        Kept for API compatibility; :meth:`calibrate` now mirrors the
        official STC-ISP algorithms directly.
        """
        challenge_data = packet[2:]
        calib_data = response[2:]
        calib_len = response[1]
        if len(calib_data) < 2 * calib_len:
            raise StcProtocolException("range calibration data missing")
        for i in range(calib_len >> 1):
            count_a, count_b = struct.unpack(
                ">HH", calib_data[4 * i: 4 * i + 4])
            trim_a, trim_b, trim_range = struct.unpack(
                ">BxBB", challenge_data[4 * i:4 * i + 4])
            if ((count_a <= target_count and count_b >= target_count)):
                target_trim = round(
                    (target_count - count_a) * (trim_b - trim_a) / (count_b - count_a) + trim_a)
                if target_trim < 6 or target_trim > 255 - 5:
                    raise StcProtocolException("frequency trimming failed")
                return (target_trim, trim_range)
        return None

    def choose_trim(self, packet, response, target_count):
        """Legacy helper for selecting the best trim value."""
        calib_data = response[2:]
        challenge_data = packet[2:]
        calib_len = response[1]
        if len(calib_data) < 2 * calib_len:
            raise StcProtocolException("trim calibration data missing")
        best = None
        best_count = sys.maxsize
        for i in range(calib_len):
            count, = struct.unpack(">H", calib_data[2 * i: 2 * i + 2])
            trim_adj, trim_range = struct.unpack(
                ">BB", challenge_data[2 * i: 2 * i + 2])
            if abs(count - target_count) < best_count:
                best_count = abs(count - target_count)
                best = (trim_adj, trim_range), count
        if not best:
            raise StcProtocolException("frequency trimming failed")
        return best

    def calibrate(self):
        """Calibrate selected user frequency and switch to transfer baudrate.

        STC-ISP v6.96S selects the calibration algorithm based on the BSL
        version for the STC8H/STC8G/STC8A-D4/STC32 families:
        BSL < 0x74 uses FUN_0043f210, BSL >= 0x74 uses FUN_0043f730.
        """
        if self.mcu_clock_hz == 0 and self.trim_frequency <= 0:
            raise StcProtocolException(
                "uncalibrated, please provide a trim value")

        user_speed = self.trim_frequency
        if user_speed <= 0:
            user_speed = self.mcu_clock_hz

        if self.bsl_version < 0x74:
            self._calibrate_compact(user_speed)
        else:
            self._calibrate_modern(user_speed)

        print("Target %.03f MHz" % (user_speed / 1E6))
        print("Adjusted frequency: %.03f MHz(%.03f%%)" % (
            (self.trim_frequency / 1E6),
            (self.trim_frequency * 100 / user_speed - 100)))

        # switch to programming frequency
        print("Switching to %d baud: " % self.baud_transfer, end="")
        sys.stdout.flush()
        reserved = getattr(self, "_switch_reserved", None)
        if reserved is not None and len(reserved) == 2:
            last_packet = bytes([0, 0, 0, 0, 0]) + reserved + bytes([0])
        else:
            last_packet = None
        packet = self._baud_switch_packet(last_packet)
        self.write_packet(packet)
        response = self.read_packet()
        if len(response) < 1 or response[0] != 0x01:
            raise StcProtocolException("incorrect magic in handshake packet")
        self.ser.baudrate = self.baud_transfer

    def build_options(self):
        """Build a packet of option data from the current configuration."""
        return super().build_options()


class Stc8gProtocol(Stc8dProtocol):
    """Protocol handler for STC8G series"""

    def __init__(self, port, handshake, baud, trim):
        Stc8dProtocol.__init__(self, port, handshake, baud, trim)


class _HidApiDevice:
    """Thin wrapper around hidapi devices producing 64-byte reports."""

    def __init__(self, device):
        self._device = device

    def write_report(self, report):
        report = bytes(report)
        if len(report) < 64:
            report += b"\x00" * (64 - len(report))
        # hidapi expects the report ID byte (0 for unnumbered reports) first.
        result = self._device.write(bytes([0x00]) + report)
        if isinstance(result, int) and result < 0:
            raise IOError("failed to write USB HID report")

    def read_report(self, timeout_ms):
        try:
            data = self._device.read(64, timeout_ms)
        except (IOError, OSError) as exc:
            raise StcFramingException("USB HID read failed: %s" % exc)
        if not data:
            return b""
        data = bytes(data)
        # Tolerate hidapi backends that leave the report ID byte in place.
        if (len(data) == 65 and data[0] == 0x00):
            data = data[1:]
        elif (len(data) >= 3 and data[0] == 0x00 and
              data[1:3] == b"\x46\xb9"):
            data = data[1:]
        return data

    def close(self):
        try:
            self._device.close()
        except Exception:
            pass


class _PyUsbHidDevice:
    """pyusb fallback transport using the HID interrupt endpoints."""

    def __init__(self, dev, ep_in, ep_out, interface, detached):
        self._dev = dev
        self._ep_in = ep_in
        self._ep_out = ep_out
        self._interface = interface
        self._detached = detached

    def write_report(self, report):
        report = bytes(report)
        if len(report) < 64:
            report += b"\x00" * (64 - len(report))
        try:
            written = self._dev.write(self._ep_out.bEndpointAddress,
                                      report, timeout=1000)
        except usb.core.USBError as exc:
            raise IOError("failed to write USB HID report: %s" % exc)
        if written != len(report):
            raise IOError("short USB HID write (%d/%d bytes)" %
                          (written, len(report)))

    def read_report(self, timeout_ms):
        try:
            data = self._dev.read(self._ep_in.bEndpointAddress, 64,
                                  timeout=timeout_ms)
        except usb.core.USBError as exc:
            err = getattr(exc, "errno", None)
            if err in (None, errno.ETIMEDOUT):
                return b""
            raise StcFramingException("USB HID read failed: %s" % exc)
        return bytes(data)

    def close(self):
        try:
            usb.util.release_interface(self._dev, self._interface.bInterfaceNumber)
        except Exception:
            pass
        if self._detached:
            try:
                self._dev.attach_kernel_driver(self._interface.bInterfaceNumber)
            except Exception:
                pass
        try:
            usb.util.dispose_resources(self._dev)
        except Exception:
            pass


def _open_hid_device(vid, pid):
    """Open the first HID device with VID/PID using hidapi or pyusb.

    Returns a transport object or None if no matching device is present.
    Raises IOError if the device exists but cannot be accessed.
    """
    if _hid_available:
        try:
            devices = _hidapi.enumerate(vid, pid)
        except Exception as exc:
            raise IOError("USB HID enumeration failed: %s" % exc)
        if not devices:
            return None
        path = devices[0].get("path")
        try:
            if hasattr(_hidapi, "device"):
                dev = _hidapi.device()
                dev.open_path(path)
            else:
                dev = _hidapi.Device(path=path)
        except Exception as exc:
            msg = str(exc)
            raise IOError(
                "cannot open USB HID device %04x:%04x (%s); "
                "check udev/permissions" % (vid, pid, msg))
        return _HidApiDevice(dev)

    if _usb_available:
        try:
            dev = usb.core.find(idVendor=vid, idProduct=pid)
        except usb.core.USBError as exc:
            raise IOError("USB HID enumeration failed: %s" % exc)
        if dev is None:
            return None
        detached = False
        try:
            try:
                dev.set_configuration()
            except usb.core.USBError:
                pass
            cfg = dev.get_active_configuration()
            intf = None
            for candidate in cfg:
                if candidate.bInterfaceClass == 3:
                    intf = candidate
                    break
            if intf is None:
                intf = cfg[(0, 0)]
            ep_in = None
            ep_out = None
            for ep in intf:
                if (usb.util.endpoint_type(ep.bmAttributes) !=
                        usb.util.ENDPOINT_TYPE_INTR):
                    continue
                if (usb.util.endpoint_direction(ep.bEndpointAddress) ==
                        usb.util.ENDPOINT_IN):
                    ep_in = ep
                else:
                    ep_out = ep
            if ep_in is None or ep_out is None:
                return None
            try:
                if dev.is_kernel_driver_active(intf.bInterfaceNumber):
                    dev.detach_kernel_driver(intf.bInterfaceNumber)
                    detached = True
            except (NotImplementedError, usb.core.USBError):
                pass
            usb.util.claim_interface(dev, intf.bInterfaceNumber)
            return _PyUsbHidDevice(dev, ep_in, ep_out, intf, detached)
        except usb.core.USBError as exc:
            err = getattr(exc, "errno", None)
            msg = str(exc)
            if (err in (errno.EACCES, errno.EPERM) or
                    "access" in msg.lower()):
                raise IOError(
                    "cannot access USB HID device %04x:%04x (%s); "
                    "check udev/permissions" % (vid, pid, msg))
            return None
    return None


class StcUsb8Protocol(Stc8dProtocol):
    """USB HID ISP protocol for the STC8/STC32 hardware USB bootloader.

    Implements the raw ``46 b9 6a/68`` STC frame transported in 64-byte HID
    reports used by the built-in "STC USB Writer" device (VID:PID
    34bf:1001), matching STC-ISP v6.96S FUN_0044b0b0/FUN_0044a6e0/
    FUN_0044a600.
    """

    PROGRAM_BLOCKSIZE = 128
    USB_VID = 0x34bf
    USB_PID = 0x1001
    HID_REPORT_SIZE = 64
    HID_TIMEOUT_MS = 1000
    ERASE_TIMEOUT_MS = 30000
    SEND_WRITE_FINISH = False

    def __init__(self, port, handshake, baud, trim):
        Stc8dProtocol.__init__(self, port, handshake, baud, trim)
        self.dev = None
        self.raw_status = b""
        self.bsl_minor = 0

    def dump_packet(self, data, receive=True):
        if self.debug:
            print("%s HID data: %s" % (("<-" if receive else "->"),
                  Utils.hexstr(data, " ")), file=sys.stderr)

    def _close_device(self):
        if self.dev is not None:
            try:
                self.dev.close()
            except Exception:
                pass
            self.dev = None

    def _transform_status(self, raw):
        """Mirror FUN_0044b0b0's USB HID status packet rearrangement.

        The USB HID bootloader reports option bytes 0/1 at status[13]/[14]
        instead of status[10]/[11] (or [8] for group C).  The official tool
        moves them into the standard positions and overwrites [13]/[14]
        with the 24 MHz / handshake-baud calibration count.
        """
        buf = bytearray(bytes(raw).ljust(64, b"\x00"))
        magic = (buf[20] << 8) | buf[21]
        category = category_for_magic(magic)
        buf[10] = buf[13]
        if category in (0x4c, 0x54, 0x58, 0x59):
            buf[8] = buf[14]
        else:
            buf[11] = buf[14]
        count = 0
        if self.baud_handshake:
            count = (24000000 // self.baud_handshake) & 0xffff
        buf[13] = (count >> 8) & 0xff
        buf[14] = count & 0xff
        return bytes(buf)

    def write_packet(self, packet_data, epilogue_len=0):
        """Send one STC frame as one or more 64-byte HID reports."""

        if self.dev is None:
            raise StcProtocolException("USB HID device is not open")
        packet = bytearray()
        packet += self.PACKET_START
        packet += self.PACKET_HOST
        packet += struct.pack(">H", len(packet_data) + 6)
        packet += packet_data
        packet += struct.pack(">H", sum(packet[2:]) & 0xffff)
        packet += self.PACKET_END
        if len(packet) % self.HID_REPORT_SIZE:
            packet += b"\x00" * (self.HID_REPORT_SIZE -
                                 (len(packet) % self.HID_REPORT_SIZE))
        self.dump_packet(bytes(packet), receive=False)
        for offset in range(0, len(packet), self.HID_REPORT_SIZE):
            self.dev.write_report(bytes(packet[offset:offset +
                                                   self.HID_REPORT_SIZE]))

    def read_packet(self, timeout_ms=None):
        """Read and validate one STC response from a HID report."""

        if self.dev is None:
            raise StcProtocolException("USB HID device is not open")
        if timeout_ms is None:
            timeout_ms = self.HID_TIMEOUT_MS
        report = self.dev.read_report(timeout_ms)
        if not report:
            raise StcFramingException("USB HID read timeout")
        report = bytes(report)
        if len(report) == 65 and report[0] == 0x00:
            report = report[1:]
        elif (len(report) >= 3 and report[0] == 0x00 and
              report[1:3] == self.PACKET_START):
            report = report[1:]
        if len(report) < 8:
            self.dump_packet(report)
            raise StcFramingException("incorrect HID report size")
        if report[0:2] != self.PACKET_START:
            self.dump_packet(report)
            raise StcFramingException("incorrect frame start")
        if report[2] != self.PACKET_MCU[0]:
            self.dump_packet(report)
            raise StcFramingException("incorrect packet direction magic")
        size, = struct.unpack(">H", report[3:5])
        frame_len = size + 2
        if size < 6 or frame_len > len(report):
            self.dump_packet(report)
            raise StcFramingException("invalid frame length")
        if report[frame_len - 1] != self.PACKET_END[0]:
            self.dump_packet(report)
            raise StcFramingException("incorrect frame end")
        packet_csum, = struct.unpack(">H", report[size - 1:size + 1])
        if packet_csum != (sum(report[2:size - 1]) & 0xffff):
            self.dump_packet(report)
            raise StcFramingException("packet checksum mismatch")
        self.dump_packet(report[:frame_len], receive=True)
        return bytes(report[5:size - 1])

    def connect(self, autoreset=False, resetcmd=False, resetpin=False):
        if not _hid_available and not _usb_available:
            raise StcProtocolException(
                "USB HID support not available. "
                "Install hidapi (recommended) or pyusb.")

        print("Waiting for MCU, please enter USB HID ISP mode: ", end="")
        sys.stdout.flush()

        self.status_packet = None
        while self.status_packet is None:
            dev = _open_hid_device(self.USB_VID, self.USB_PID)
            if dev is None:
                time.sleep(0.5)
                continue
            self.dev = dev
            try:
                self.write_packet(bytes([0x00]))
                raw = self.read_packet()
                if len(raw) < 23 or raw[0] != 0x00:
                    raise StcFramingException(
                        "invalid USB HID status packet")
            except (StcFramingException, StcProtocolException, IOError):
                self._close_device()
                time.sleep(0.5)
                continue
            self.raw_status = bytes(raw).ljust(64, b"\x00")
            self.status_packet = self._transform_status(raw)

        self.initialize_model()
        print("done")

    def initialize_status(self, packet):
        super().initialize_status(packet)
        # Official FUN_0043cc40 stores the full status byte 22 into
        # this+0x17c and compares that value in the BSL feature checks.
        self.bsl_minor = packet[22]
        status = self.raw_status if self.raw_status else bytes(packet).ljust(64, b"\x00")
        mode, selected = select_preset_trim(
            self.model.magic, self.trim_frequency, self.bsl_version,
            self.bsl_minor, status)
        if mode == "preset":
            self.trim_frequency, self.trim_value, self.trim_divider = selected
        elif mode == "error":
            raise StcProtocolException(
                "unsupported IRC frequency for USB HID preset trim; "
                "omit -t to keep the current frequency or choose a "
                "model-preset frequency")
        else:
            frequency, = struct.unpack(">I", status[1:5])
            if frequency in (0, 0xffffffff):
                raise StcProtocolException(
                    "uncalibrated, please provide a trim value")
            self.trim_frequency = frequency
            self.trim_value = (status[5], status[6])
            self.trim_divider = status[7]

    def handshake(self):
        print("Initializing: ", end="")
        sys.stdout.flush()

        time.sleep(0.01)
        self.write_packet(bytes([0x01, 0x00, 0x00, 0x00, 0x00, 0x00,
                                 0x00, 0x80]))
        response = self.read_packet()
        if len(response) != 1 or response[0] != 0x01:
            raise StcProtocolException("incorrect magic in handshake packet")
        time.sleep(0.01)

        self.write_packet(bytes([0x05, 0x00, 0x00, 0x5a, 0xa5]))
        response = self.read_packet()
        if len(response) == 2:
            if response[0] == 0x0f:
                raise StcProtocolException("MCU is locked")
            if response[0] == 0x0e:
                raise StcProtocolException(
                    "MCU rejected handshake (key error)")
        if len(response) < 1 or response[0] != 0x05:
            raise StcProtocolException("incorrect magic in handshake packet")
        time.sleep(0.01)
        print("done")

    def _old_erase_bsl(self):
        return (self.bsl_version < 0x73 or
                (self.bsl_version == 0x73 and self.bsl_minor < 0x0d) or
                (self.bsl_version == 0x74 and self.bsl_minor < 3))

    def _extra_erase_blocks(self, size, reference):
        if size <= reference:
            return 0
        return ((size - reference) + 0x1ff) >> 9

    def erase_flash(self, erase_size, flash_size):
        print("Erasing flash: ", end="")
        sys.stdout.flush()

        size = len(self.code_data) if self.code_data is not None else erase_size
        arg1 = 0
        arg2 = 0
        if self._old_erase_bsl():
            extra = self._extra_erase_blocks(size, self.model.code)
            arg1 = extra & 0xff
        else:
            category = category_for_magic(self.model.magic)
            if category in (0x4c, 0x59):
                if self.code_data is not None:
                    leading_ff = (len(self.code_data) -
                                  len(self.code_data.lstrip(b"\xff")))
                else:
                    leading_ff = 0
                pages = (leading_ff & 0xfffe00) >> 8
                arg1 = (pages >> 8) & 0xff
                arg2 = pages & 0xff
            else:
                if len(self.status_packet) > 16:
                    code_ref = (self.status_packet[16] & 0xfe) * 0x100
                else:
                    code_ref = self.model.code
                extra = self._extra_erase_blocks(size, code_ref)
                arg1 = extra & 0xff

        packet = bytes([0x03, arg1, arg2, 0x5a, 0xa5])
        self.write_packet(packet)
        response = self.read_packet(self.ERASE_TIMEOUT_MS)
        if len(response) != 8 or response[0] != 0x03:
            raise StcProtocolException("incorrect magic in erase packet")
        self.uid = response[1:8]
        time.sleep(0.01)
        print("done")

    def program_flash(self, data):
        for offset in range(0, len(data), self.PROGRAM_BLOCKSIZE):
            block = data[offset:offset + self.PROGRAM_BLOCKSIZE]
            if len(block) < self.PROGRAM_BLOCKSIZE:
                block += b"\xff" * (self.PROGRAM_BLOCKSIZE - len(block))

            command = 0x22
            if offset == 0:
                command |= 0x20
            else:
                command &= ~0x20
            if offset < 0x10000:
                command |= 0x10
            else:
                command &= ~0x10

            if all(b == 0xff for b in block):
                self.progress_cb(offset, self.PROGRAM_BLOCKSIZE, len(data))
                continue

            if self.bsl_version >= 0x75:
                header = bytes([command,
                                (offset >> 8) & 0xff, offset & 0xff,
                                (offset >> 24) & 0xff,
                                (offset >> 16) & 0xff])
            else:
                header = bytes([command,
                                (offset >> 8) & 0xff, offset & 0xff,
                                0x5a, 0xa5])
            self.write_packet(header + bytes(block))
            response = self.read_packet()
            if (len(response) != 2 or
                    response[0] != (command & 0x0f) or
                    response[1] != 0x54):
                raise StcProtocolException(
                    "incorrect magic in write packet")
            self.progress_cb(offset, self.PROGRAM_BLOCKSIZE, len(data))
        self.progress_cb(len(data), self.PROGRAM_BLOCKSIZE, len(data))

    def program_options(self):
        print("Setting options: ", end="")
        sys.stdout.flush()

        time.sleep(0.01)
        packet = bytes([0x04, 0x00, 0x00, 0x5a, 0xa5])
        packet += self.build_options()
        self.write_packet(packet)
        response = self.read_packet()
        if (len(response) < 2 or response[0] != 0x04 or
                response[1] != 0x54):
            raise StcProtocolException("incorrect magic in option packet")
        print("done")

        if self.uid:
            print("Target UID: %s" % Utils.hexstr(self.uid))

    def disconnect(self):
        if self.dev is not None:
            try:
                self.write_packet(bytes([0xff]))
                time.sleep(0.05)
            except Exception:
                pass
            self._close_device()
        print("Disconnected!")
