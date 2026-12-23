#Author: Alistair Chambers
#This version has been tested with the MEA2100-mini system. It should work with other MEA2100 systems, but has not been tested.
import os
import time
import threading
from queue import Queue
import numpy as np

import clr
try:
    from System import Int32, Boolean, UInt32
except (ImportError, ModuleNotFoundError):
    Int32 = int; Boolean = bool; UInt32 = int

class MEARecorder:
    def __init__(self, dll_path: str, num_channels: int = 60, sampling_rate: int = 25000):
        self.dll_path = dll_path
        self.num_channels = num_channels
        self.sampling_rate = sampling_rate
        self.callback_threshold = self.sampling_rate // 20  # 50ms windows
        self.data_queue = Queue(maxsize=100)
        
        self.device = None
        self.mcs_module = None
        self.is_recording = False
        self.hardware_available = False
        
        self._simulation_thread = None
        self._simulation_active = False

    def _load_dll(self):
        if not os.path.exists(self.dll_path):
            print(f"DLL not found at {self.dll_path}. Running in simulation mode.")
            return False
        clr.AddReference(self.dll_path)
        import Mcs.Usb as mcs 
        self.mcs_module = mcs
        self.hardware_available = True
        return True

    def on_channel_data(self, x, cbHandle, numSamples):
        """Callback fired by the MEA hardware when a data block is ready."""
        try:
            data_arrays, _ = self.device.ChannelBlock.ReadAsFrameArrayI32(
                0, 0, self.callback_threshold, Int32(0)
            )
            data_array = np.asarray(data_arrays, dtype=np.int32)
            if not self.data_queue.full():
                self.data_queue.put(data_array)
        except Exception as e:
            print(f"Error in MEA callback: {e}")

    def connect(self) -> bool:
        """Connects to the MEA device. Falls back to simulation if no hardware is found."""
        if not self._load_dll():
            return False
            
        try:
            device_list = self.mcs_module.CMcsUsbListNet(self.mcs_module.DeviceEnumNet.MCS_DEVICE_USB)
            if device_list.Count == 0:
                return False

            self.device = self.mcs_module.CMeaDeviceNet(self.mcs_module.McsBusTypeEnumNet.MCS_USB_BUS)
            self.device.ChannelDataEvent += self.on_channel_data
            self.device.Connect(device_list.GetUsbListEntry(0))

            # Hardware configuration
            self.device.SetSamplerate(self.sampling_rate, 1, 0)
            self.device.SetVoltageRangeByIndex(0, 0)
            self.device.SetDataMode(self.mcs_module.DataModeEnumNet.Signed_32bit, 0)
            self.device.SetNumberOfChannels(0)
            self.device.SetNumberOfAnalogChannels(self.num_channels, 0, 0, 0, 0)
            self.device.EnableDigitalIn(Boolean(False), UInt32(0))
            self.device.EnableChecksum(False, 0)

            block = self.device.GetChannelsInBlock(0)
            m_channels = block // 2
            self.device.ChannelBlock.SetSelectedData(
                m_channels, self.sampling_rate, self.callback_threshold,
                self.mcs_module.SampleSizeNet.SampleSize32Signed, 
                self.mcs_module.SampleDstSizeNet.SampleDstSize32, block
            )
            return True
        except Exception as e:
            print(f"MEA connection error: {e}")
            return False

    def start_acquisition(self) -> bool:
        """Starts reading data into the queue."""
        if self.hardware_available and self.device:
            try:
                self.device.StartDacq()
                self.is_recording = True
                return True
            except Exception as e:
                print(f"Failed to start MEA hardware acquisition: {e}")
                return False

        return False

    def stop_acquisition(self):
        """Halts the acquisition block."""
        if self.hardware_available and self.device and self.is_recording:
            try:
                self.device.StopDacq()
            except Exception as e:
                print(f"Error occurred while stopping MEA acquisition: {e}")
                

        self._simulation_active = False
        self.is_recording = False

    def get_data_chunk(self) -> np.ndarray:
        """Pull the latest chunk of data from the acquisition queue."""
        if not self.data_queue.empty():
            return self.data_queue.get()
        return np.array([])

    def disconnect(self):
        self.stop_acquisition()
        if self.hardware_available and self.device:
            try:
                self.device.Disconnect()
            except Exception:
                pass
            self.device = None

   