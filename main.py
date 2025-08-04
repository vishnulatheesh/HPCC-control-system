from collections import deque

import numpy as np
import self
from pyqtgraph.examples.MultiDataPlot import widget
from tinkerforge.ip_connection import IPConnection
from tinkerforge.bricklet_thermocouple_v2 import BrickletThermocoupleV2
from tinkerforge.bricklet_industrial_dual_0_20ma_v2 import BrickletIndustrialDual020mAV2
from tinkerforge.bricklet_industrial_dual_analog_in_v2 import BrickletIndustrialDualAnalogInV2
from tinkerforge.bricklet_industrial_analog_out_v2 import BrickletIndustrialAnalogOutV2
import datetime as dt
import random
from random import randrange
import time
import threading

from PyQt5.QtWidgets import QMainWindow, QApplication, QVBoxLayout
from PyQt5.uic import loadUi
import sys

from pyqtgraph import PlotWidget
import pyqtgraph as pg

from PyQt5.QtGui import QPixmap
from PyQt5.QtCore import Qt
import os
import csv


try:
    ipcon = IPConnection()
except Exception as e:
    print("IP Connection error:", e)

# -------------------------------
# Sample rates of sensor reading (Value in Hz)
# -------------------------------
## 1000Hz = 1ms cycle time
## 100Hz = 10ms cycle time
## 10Hz = 100ms cycle time
temp_samplerate = 100
press_samplerate = 100
valve_samplerate = 100

# -------------------------------
# Sensor Buffer Variables (timestamp, temperature)
# -------------------------------
sensor_buffers = {
    'JmJ': deque(maxlen=temp_samplerate*30),     #Temp 1
    'JmH': deque(maxlen=temp_samplerate*30),      #Temp 2
    'JmK': deque(maxlen=temp_samplerate*30),    #Temp 3
    '28d6': deque(maxlen=press_samplerate*30),    #Press 1
    'Pressne': deque(maxlen=press_samplerate*30),    #Press 2
    'ValOut' : deque(maxlen=valve_samplerate*30),     #Valve opening output from valve
    '27Cp' : deque(maxlen=valve_samplerate*30)      #Valve opening input
}

# -------------------------------
# Thread for Sensor reading
# -------------------------------
def start_sensor_thread(host, port, uid_thermo_list, uid_pressure_list, uid_valve_list, buffer_dict, ipcon):
    def run():

        try:
            ipcon.connect(host, port)

            # Thermocouple setup
            for uid in uid_thermo_list:
                try:
                    tc = BrickletThermocoupleV2(uid, ipcon)

                    def make_thermo_callback(sensor_uid):
                        return lambda temperature: buffer_dict[sensor_uid].append(
                            (dt.datetime.now(), temperature / 100.0))

                    tc.register_callback(tc.CALLBACK_TEMPERATURE, make_thermo_callback(uid))
                    tc.set_temperature_callback_configuration((1/temp_samplerate)*1000, False, 'x', 0, 0)  # (Value in millisecond) 100ms=10Hz
                except Exception as e:
                    print(f"Failed to initialize temperature sensor {uid}:", e)

            # Pressure sensor setup (Industrial Dual Analog In)
            for uid in uid_pressure_list:
                try:
                    sensor = BrickletIndustrialDualAnalogInV2(uid, ipcon)

                    def make_pressure_callback(sensor_uid):
                        def callback(channel, value):
                            pressure11 = value * 0.0016 ## voltage in millivolts - convert to volts (10^-3) then convert to bars(0-16)
                            pressure1 = round(pressure11, 4)
                            pressure00 = value * 0.006 ## voltage in millivolts - convert to volts then convert to bars (0-60)
                            #5.9450 (value - 0.073) + 0.9920
                            pressure0 = round(pressure00, 4)
                            if channel == 0:
                                buffer_dict["Pressne"].append((dt.datetime.now(), pressure0))
                            elif channel == 1:
                                buffer_dict[sensor_uid].append((dt.datetime.now(), pressure1))
                        return callback

                    # Channel 0 and 1, connected to the pressure sensors. ### Channel0 = PressNE; Channel1 = PressI
                    sensor.register_callback(sensor.CALLBACK_VOLTAGE, make_pressure_callback(uid))
                    sensor.set_voltage_callback_configuration(0, (1/press_samplerate)*1000, False, "x", 0, 0)  # 100ms=10Hz
                    sensor.set_voltage_callback_configuration(1, (1/press_samplerate)*1000, False, "x", 0, 0)  # 100ms=10Hz
                except Exception as e:
                    print(f"Failed to initialize pressure sensor {uid}:", e)

            '''def mock_pressure_data():
                while True:
                    for uid in uid_pressure_list:
                        value = round(random.uniform(4.9, 5.1), 2)  # 2 decimal places
                        buffer_dict["28d6"].append((dt.datetime.now(), value))
                        buffer_dict["Pressne"].append((dt.datetime.now(), value))
                        #print(dt.datetime.now())
                    time.sleep(0.1)  # 100ms delay

            threading.Thread(target=mock_pressure_data, daemon=True).start()'''

            # Valve opening sensor setup (Industrial Dual 0-20mA)
            for uid in uid_valve_list:
                try:
                    sensor = BrickletIndustrialDual020mAV2(uid, ipcon)

                    def make_valve_callback(sensor_uid):
                        def callback(channel, current):
                            ## current in nanoamps - convert to milliamps (10^-6) then convert to valve position (0-100)%
                            percent1 = (((current / 1000000.0) - 4) / 16) * 100
                            percent = round(max(0.0, min(percent1, 100.0)),4)
                            if channel == 0:
                                buffer_dict[sensor_uid].append((dt.datetime.now(), percent))
                            elif channel == 1:
                                buffer_dict["ValOut"].append((dt.datetime.now(), percent))
                        return callback

                    # Channel 0 and 1, connected to the valve sensors. ### Channel0 = Valve Input; Channel1 = Valve Output
                    sensor.register_callback(sensor.CALLBACK_CURRENT, make_valve_callback(uid))
                    sensor.set_current_callback_configuration(0, (1/valve_samplerate)*1000, False, 'x', 0, 0)  # 100ms=10Hz
                    sensor.set_current_callback_configuration(1, (1/valve_samplerate)*1000, False, 'x', 0, 0)  # 100ms=10Hz
                except Exception as e:
                    print(f"Failed to initialize valve opening sensor {uid}:", e)

            # Just sleep forever to keep the thread alive
            while True:
                time.sleep(1)

        except Exception as e:
            print("Sensor thread error:", e)
        finally:
            ipcon.disconnect()

    threading.Thread(target=run, daemon=True).start()

# -------------------------------
# Start Sensor thread
# -------------------------------
start_sensor_thread(
    host="localhost",
    port=4223,
    uid_thermo_list=["JmJ", "JmH", "JmK"],  # Replace with actual thermocouple UIDs
    uid_pressure_list=["28d6"],  # Replace with actual pressure sensor UIDs
    uid_valve_list=["27Cp"],  # Replace with actual valve sensor UIDs (Industrial Dual 0-20mA)
    buffer_dict=sensor_buffers,  # The shared dictionary for storing data
    ipcon=ipcon
)

# -------------------------------
# Initialize Valve Output Device
# -------------------------------
try:
    valve_output_device = BrickletIndustrialAnalogOutV2("29Tp", ipcon)  # <-- Replace "XYZ" with actual UID
    valve_output_device.set_current(20000) # takes microamps
    valve_output_device.set_enabled(True)
except Exception as e:
    print(f"Failed to initialize valve output sensor 29Tp:", e)

# ---------------------------------------------
# Pressure PID with anti-wind-up and slew limit
# ---------------------------------------------
class PressureController:
    def __init__(self, valve, kp=-0.5, ki=-0.00, kd=-0.00,
                 loop_dt=0.1, deadband=0.00, slew=20):
        self.valve = valve
        self.kp, self.ki, self.kd = kp, ki*loop_dt, kd/loop_dt
        self.dt          = loop_dt
        self.deadband    = deadband
        self.slew        = slew
        self.setpoint    = 0.0      # bar (update from spinbox)
        self.out_pct     = 0.0      # current valve %-open
        self.i_term      = 0.0
        self.prev_err    = 0.0

    def update(self, pv):
        err = self.setpoint - pv
        #if abs(err) < self.deadband:
            #err = 0.0                         # ignore tiny errors

        # --- PID maths -------------------------------------------------
        p = self.kp * err
        self.i_term = max(-100, min(100, self.i_term + self.ki * err))  # clamp integrator
        d = self.kd * (err - self.prev_err)

        new_pct = self.out_pct + p + self.i_term + d


        # --- rate-limit & clamp ---------------------------------------
        new_pct = self.out_pct + max(-self.slew, min(self.slew, new_pct - self.out_pct))
        new_pct = max(0, min(100, new_pct))     # 0-100 %
        if new_pct:
            print(new_pct)

        # --- push to hardware -----------------------------------------
        mA = 4 + (new_pct/100)*16               # 4–20 mA
        self.valve.set_current(int(mA*1000))    # Bricklet needs µA

        # --- book-keeping ---------------------------------------------
        self.prev_err = err
        self.out_pct  = new_pct

# -------------------------------
# Main UI Class
# -------------------------------

class MainUI(QMainWindow):
    def __init__(self, valve_output_device):
        super(MainUI,self).__init__()

        loadUi("Main window.ui", self)

        # Load and display the image
        pixmap = QPixmap("img7.png")  # Use your image file here
        self.image.setPixmap(pixmap)
        #scaled = pixmap.scaled(self.image.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        #self.image.setPixmap(scaled)

        self.image.setFixedSize(400, 700) ### (400, 700 for big screen and 300, 430 for small screen)
        self.image.setScaledContents(True)

        # Graph Background and Foreground colour
        pg.setConfigOption('background', ('#142143'))
        pg.setConfigOption('foreground', (211,211,211))
        pg.setConfigOptions(antialias=True)

        # Initialize Graphs
        self.temp_ne_curve = self.init_graph(self.temp_ne, title="T1 Nozzle End Temperature", ylabel="Temp °C", ymin=24, ymax=30)
        self.temp_b_curve = self.init_graph(self.temp_b, title="T2 Body Temperature", ylabel="Temp °C", ymin=24, ymax=30)
        self.temp_i_curve = self.init_graph(self.temp_i, title="T3 Internal Temperature", ylabel="Temp °C", ymin=24, ymax=30)
        self.press_i_curve, self.press_i_ref_curve = self.init_press_i_graph(self.press_i, title="P1 Internal Pressure", ylabel="Pressure (bar)", ymin=0, ymax=10)
        self.press_ne_curve = self.init_graph(self.press_ne, title="P2 Nozzle End Pressure", ylabel="Pressure (bar)", ymin=0, ymax=10)
        self.vo_curve = self.init_graph(self.vo, title="Valve Opening", ylabel="Percent %", ymin=0, ymax=100)

        # Graph update timer
        self.timer = pg.QtCore.QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(50)

        # Logging buttons
        self.startlogging.setEnabled(False)
        self.is_logging = False
        self.startlogging.clicked.connect(self.toggle_logging)
        self.createlog.clicked.connect(lambda: self.create_csv_file())
        active_log_file = None
        threading.Thread(target=self.log_data_loop, daemon=True).start()

        # Set Pressure
        self.apply_press.clicked.connect(self.set_spinbox_value)
        self.set_press_i = 0
        self.array_set_press_i = np.full(press_samplerate*30, 0)

        #Control Loop
        self.current_valve_percent = 100.0
        #self.current_valve_current = 20000
        self.control_enabled = False
        self.startstop.clicked.connect(self.toggle_control_loop)
        #threading.Thread(target=self.control_loop, args=(valve_output_device,), daemon=True).start()
        self.pid = PressureController(valve_output_device)  # uses defaults above
        threading.Thread(target=self.pid_loop, daemon=True).start()

    #-----------------------------
    #Function to initialize graphs
    #-----------------------------
    def init_graph(self, widget, title="", ylabel="", ymin="", ymax=""):
        glw = pg.GraphicsLayoutWidget()
        glw.setStyleSheet("border: 2px solid black;")
        widget.setLayout(QVBoxLayout())
        widget.layout().addWidget(glw)

        #Configure Plot
        plot = glw.addPlot(title=f'<span style="font-size:10pt; font-weight:bold;">{title}</span>')
        plot.setLabel('left', f'<span style="font-weight: bold;">{ylabel}</span>')
        #plot.setLabel('bottom', 'Time (s)')
        plot.enableAutoRange('y', False)
        plot.setYRange(ymin, ymax)
        plot.getViewBox().setBackgroundColor('#9aafc2')

        # Set grid line opacity directly
        plot.showGrid(x=True, y=True, alpha=0.2)  # 0.0 to 1.0 for transparency

        # Disable mouse interaction on X-axis
        plot.getViewBox().setMouseEnabled(x=False, y=True)

        #Return curve for plotting
        curve = plot.plot() # (pen='r') # graph colour
        return curve

    def init_press_i_graph(self, widget, title="", ylabel="", ymin="", ymax=""):
        glw = pg.GraphicsLayoutWidget()
        glw.setStyleSheet("border: 2px solid black;")
        widget.setLayout(QVBoxLayout())
        widget.layout().addWidget(glw)

        # Configure Plot
        plot = glw.addPlot(title=f'<span style="font-size:10pt; font-weight:bold;">{title}</span>')
        plot.setLabel('left', f'<span style="font-weight: bold;">{ylabel}</span>')
        # plot.setLabel('bottom', 'Time (s)')
        plot.enableAutoRange('y', False)
        plot.setYRange(ymin, ymax)
        plot.getViewBox().setBackgroundColor('#9aafc2')

        # Set grid line opacity directly
        plot.showGrid(x=True, y=True, alpha=0.2)  # 0.0 to 1.0 for transparency

        # Disable mouse interaction on X-axis
        plot.getViewBox().setMouseEnabled(x=False, y=True)

        # Create main data curve and reference line
        curve1 = plot.plot()  # Main curve
        curve2 = plot.plot()  # Reference line

        return curve1, curve2

    #--------------------------
    #Function to Update Graphs
    #--------------------------
    def update(self):
        self.temp_ne_update()
        self.temp_b_update()
        self.temp_i_update()
        self.press_i_update()
        self.press_ne_update()
        self.vo_update()

    def temp_ne_update(self):
        buffer = sensor_buffers['JmJ']
        values = deque((v for (_, v) in list(buffer)[-temp_samplerate*30:]), maxlen=temp_samplerate*30)
        while len(values)<temp_samplerate*30:
            values.append(np.nan)
        x_vals = np.linspace(0, 30, num=len(values))
        self.pen=pg.mkPen('b', width = 2)
        self.temp_ne_curve.setData(x=x_vals, y=values, pen=self.pen)

    def temp_b_update(self):
        buffer = sensor_buffers['JmH']
        values = deque((v for (_, v) in list(buffer)[-temp_samplerate*30:]), maxlen=temp_samplerate*30)
        while len(values)<temp_samplerate*30:
            values.append(np.nan)
        x_vals = np.linspace(0, 30, num=len(values))
        self.pen=pg.mkPen('b', width = 2)
        self.temp_b_curve.setData(x=x_vals, y=values, pen=self.pen)

    def temp_i_update(self):
        buffer = sensor_buffers['JmK']
        values = deque((v for (_, v) in list(buffer)[-temp_samplerate*30:]), maxlen=temp_samplerate*30)
        while len(values)<temp_samplerate*30:
            values.append(np.nan)
        x_vals = np.linspace(0, 30, num=len(values))
        self.pen=pg.mkPen('b', width = 2)
        self.temp_i_curve.setData(x=x_vals, y=values, pen=self.pen)

    def press_i_update(self):
        buffer = sensor_buffers['28d6']
        values = deque((v for (_, v) in list(buffer)[-press_samplerate*30:]), maxlen=press_samplerate*30)
        while len(values)<press_samplerate*30:
            values.append(np.nan)
        x_vals = np.linspace(0, 30, num=len(values))
        self.redpen=pg.mkPen('r', width = 2)
        self.press_i_curve.setData(x=x_vals, y=values, pen=self.redpen)
        # Reference line from QDoubleSpinBox
        self.greenpen = pg.mkPen((0,120,0), width = 2, style=pg.QtCore.Qt.DashLine)
        self.press_i_ref_curve.setData(x=x_vals, y=self.array_set_press_i, pen=self.greenpen)

    def press_ne_update(self):
        buffer = sensor_buffers['Pressne']
        values = deque((v for (_, v) in list(buffer)[-press_samplerate*30:]), maxlen=press_samplerate*30)
        while len(values)<press_samplerate*30:
            values.append(np.nan)
        x_vals = np.linspace(0, 30, num=len(values))
        self.pen=pg.mkPen('r', width = 2)
        self.press_ne_curve.setData(x=x_vals, y=values, pen=self.pen)

    def vo_update(self):
        buffer = sensor_buffers['27Cp']
        values = deque((v for (_, v) in list(buffer)[-valve_samplerate*30:]), maxlen=valve_samplerate*30)
        while len(values)<valve_samplerate*30:
            values.append(np.nan)
        x_vals = np.linspace(0, 30, num=len(values))
        self.pen=pg.mkPen('g', width = 2)
        self.vo_curve.setData(x=x_vals, y=values, pen=self.pen)

    #------------------------------
    # Function to create CSV file
    #------------------------------
    def create_csv_file(self):
        global active_log_file

        file_name = self.filename.text().strip()
        directory = self.filepath.text().strip()

        # Validate filename
        if not file_name:
            self.statusbar.showMessage("Filename cannot be empty.", 5000)
            self.statusbar.setStyleSheet("color: red;")
            return

        # Ensure filename ends with .csv
        if not file_name.endswith(".csv"):
            file_name += ".csv"

        # Default to current script directory if no path is given
        if not directory:
            directory = os.path.dirname(os.path.abspath(__file__))

        # Ensure the directory exists
        if not os.path.exists(directory):
            try:
                os.makedirs(directory)
            except Exception as e:
                self.statusbar.showMessage("Error: Invalid Path", 5000)
                self.statusbar.setStyleSheet("color: red;")
                return

        # Full path to the file
        full_path = os.path.join(directory, file_name)

        # Check if file already exists
        if os.path.exists(full_path):
            self.statusbar.showMessage("Error: File already exists", 5000)
            self.statusbar.setStyleSheet("color: red;")
            return

        try:
            # Create and write header row
            with open(full_path, mode='w', newline='') as file:
                writer = csv.writer(file)
                writer.writerow(["Timestamp","Sensor_ID","Value","Set Pressure"])
                ''' "TS_IP",
                    "Internal Pressure",
                    "TS_IT",
                    "Internal Temperature",
                    "TS_BT",
                    "Body Temperature",
                    "TS_NET",
                    "Nozzle End Temperature",
                    "TS_NEP",
                    "Nozzle End Pressure",
                    "TS_VO(out)",
                    "Valve Opening % (Output)",
                    "TS_VO(in)",
                    "Valve Opening % (input)",
                    "Set Pressure"
                ])'''

            active_log_file = full_path  # Lock file name
            self.startlogging.setEnabled(True)  # Enable Start Logging button
            self.statusbar.showMessage(f"File '{full_path}' created!", 5000)
            self.statusbar.setStyleSheet("color: green;")

        except Exception as e:
            self.statusbar.showMessage("Error: Could not create file: Check characters in file name", 5000)
            self.statusbar.setStyleSheet("color: red;")

    # -------------------------------
    # Logging toggle setup
    # -------------------------------
    def toggle_logging(self):
        if self.is_logging:
            self.is_logging = False
            self.startlogging.setText("Start Logging")
            self.statusbar.showMessage("Logging Stopped", 5000)
            self.statusbar.setStyleSheet("color: red;")
            self.startlogging.setEnabled(False)
        else:
            self.is_logging = True
            self.startlogging.setText("Stop Logging")
            self.statusbar.showMessage("Logging Started", 5000)
            self.statusbar.setStyleSheet("color: green;")

    # -------------------------------
    # Control loop toggle setup
    # -------------------------------
    def toggle_control_loop(self):
        if self.control_enabled:
            self.control_enabled = False
            self.startstop.setText("Start Control")
            self.statusbar.showMessage("Control Stopped", 5000)
            self.statusbar.setStyleSheet("color: red;")
        else:
            self.control_enabled = True
            self.startstop.setText("Stop Control")
            self.statusbar.showMessage("Control Started", 5000)
            self.statusbar.setStyleSheet("color: green;")

    # -------------------------------
    # Set spinbox value - Set Pressure
    # -------------------------------
    def set_spinbox_value(self):
        self.set_value = round(self.spinbox.value(),4)
        self.set_press_i = round(self.set_value, 2)
        self.array_set_press_i = np.full(press_samplerate*30, self.set_press_i)
        # Tell the PID
        self.pid.setpoint = self.set_press_i

    # -------------------------------
    # PID helper function - to feed data to PID
    # -------------------------------
    def pid_loop(self):
        """
        Runs in its own daemon thread.
        Feeds latest pressure to the PID whenever control is enabled.
        """
        while True:
            if self.control_enabled:
                # keep the set-pressure & setpoint linked
                self.pid.setpoint = self.set_press_i

                # ---- pull actual valve position ----
                vb = sensor_buffers['27Cp']
                if vb:
                    measured = vb[-1][1]
                    if abs(measured - self.pid.out_pct) > 1:
                        self.pid.out_pct = measured  # sync to measured %

                # ---- pull latest pressure value ----
                buf = sensor_buffers['28d6']
                if buf:  # latest sensor value
                    pv = buf[-1][1]
                    self.pid.update(pv)
            time.sleep(self.pid.dt)

    # -------------------------------
    # Function to log data from sensor buffers to csv.
    # -------------------------------
    def log_data_loop(self):
        last_logged_time = None  # track last log
        while True:
            if self.is_logging and active_log_file:
                try:
                    snapshot = {
                        key: list(sensor_buffers[key]) for key in sensor_buffers
                    }

                    rows_to_write = []

                    for sensor_id, data in snapshot.items():
                        for ts, val in data:
                            if last_logged_time is None or ts > last_logged_time:
                                row = [
                                    ts.strftime("%Y-%m-%d %H:%M:%S.%f"),
                                    sensor_id,
                                    val,
                                    self.set_value
                                ]
                                rows_to_write.append(row)

                    if rows_to_write:
                        rows_to_write.sort(key=lambda x: x[0])  # sort by timestamp

                        with open(active_log_file, mode='a', newline='') as file:
                            writer = csv.writer(file)
                            if file.tell() == 0:
                                writer.writerow(["timestamp", "sensor_id", "value", "setpoint"])
                            writer.writerows(rows_to_write)
                            writer.writerow([])

                        last_logged_time = max(
                            dt.datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S.%f") for row in rows_to_write)

                except Exception as e:
                    print("Logging error:", e)

            time.sleep(2) # (Value in seconds) Log every 0.1 sec = 10 Hz



    '''def log_data_loop(self):
        last_logged_time = None  # timestamp of last written entry
        while True:
            if self.is_logging and active_log_file:
                try:
                    snapshot = {
                        key: list(sensor_buffers[key]) for key in ['28d6', 'JmK', 'JmH', 'JmJ', 'Pressne', 'ValOut', '27Cp']
                    }

                    # Filter each sensor's snapshot to only new data
                    filtered = {}
                    for key, data in snapshot.items():
                        if last_logged_time:
                            filtered[key] = [(ts, val) for ts, val in data if ts > last_logged_time]
                        else:
                            filtered[key] = data

                    # Find the maximum number of new entries (independent lengths)
                    max_rows = max(len(filtered[key]) for key in filtered)

                    rows_to_write = []

                    for i in range(max_rows):
                        def safe_get(lst, index):
                            return lst[index] if index < len(lst) else (None, None)

                        ts_press_i, val_press_i = safe_get(filtered['28d6'], i)
                        ts_temp_i, val_temp_i = safe_get(filtered['JmK'], i)
                        ts_temp_b, val_temp_b = safe_get(filtered['JmH'], i)
                        ts_temp_ne, val_temp_ne = safe_get(filtered['JmJ'], i)
                        ts_press_ne, val_press_ne = safe_get(filtered['Pressne'], i)
                        ts_ValOut, val_ValOut = safe_get(filtered['ValOut'], i)
                        ts_ValIn, val_ValIn = safe_get(filtered['27Cp'], i)

                        row = [
                            ts_press_i.strftime("%Y-%m-%d %H:%M:%S.%f") if ts_press_i else None, val_press_i,
                            ts_temp_i.strftime("%Y-%m-%d %H:%M:%S.%f") if ts_temp_i else None, val_temp_i,
                            ts_temp_b.strftime("%Y-%m-%d %H:%M:%S.%f") if ts_temp_b else None, val_temp_b,
                            ts_temp_ne.strftime("%Y-%m-%d %H:%M:%S.%f") if ts_temp_ne else None, val_temp_ne,
                            ts_press_ne.strftime("%Y-%m-%d %H:%M:%S.%f") if ts_press_ne else None, val_press_ne,
                            ts_ValOut.strftime("%Y-%m-%d %H:%M:%S.%f") if ts_ValOut else None, val_ValOut,
                            ts_ValIn.strftime("%Y-%m-%d %H:%M:%S.%f") if ts_ValIn else None, val_ValIn,
                            self.set_value
                        ]

                        rows_to_write.append(row)

                    with open(active_log_file, mode='a', newline='') as file:
                        writer = csv.writer(file)
                        writer.writerows(rows_to_write)

                    # Update last_logged_time using latest Pressi timestamp (or the max timestamp from all)
                    all_latest_times = [ts for (ts, _) in filtered['28d6'] if ts is not None]
                    if all_latest_times:
                        last_logged_time = max(all_latest_times)

                except Exception as e:
                    print("Logging error:", e)
            time.sleep(2)  # (Value in seconds) Log every 0.1 sec = 10 Hz'''

    # -------------------------------
    # Function for control loop
    # -------------------------------
    '''def control_loop(self, valve_output_device):
        Kp = 0.2  # proportional gain – tune to your plant
        Ki = 0.05
        Kd = 0.02
        deadband = 0.02  # bar – ignore tiny errors to avoid chatter
        loop_dt = 0.1  # 0.1 s → 10 Hz → 100ms (value in seconds)
        i_term = 0
        prev_error = 0

        while True:
            if self.control_enabled:  # ✅ Now controlled via UI button
                try:
                    pressure_data = sensor_buffers['28d6']
                    if pressure_data:
                        current_pressure = pressure_data[-1][1]
                        error = self.set_press_i - current_pressure
                        if abs(error) < deadband:
                            time.sleep(loop_dt)
                            continue
                        p = error * Kp
                        i_term += error * Ki
                        i_term = min(max(i_term, -100),100)
                        d = Kd * (error - prev_error)

                        if error > 0.5: #(positive error, set higher than current)
                            self.new_valve_current = self.current_valve_current - 200
                        elif error < -0.5: #(negative error, set lower than current)
                            self.new_valve_current = self.current_valve_current + 200

                        elif 0 < error < 0.5:
                            self.new_valve_current = self.current_valve_current - 50
                        elif 0 > error > -0.5:
                            self.new_valve_current = self.current_valve_current + 50

                        self.new_valve_current = max(0.0, min(20000.0, self.new_valve_current))
                        valve_output_device.set_current(self.new_valve_current)  # device expects µA

                        #self.new_valve_percent = self.current_valve_percent - (p + i_term + d)
                        #self.new_valve_percent = max(0.0, min(100.0, self.new_valve_percent))
                        #mA = 4 + (self.new_valve_percent / 100.0) * 16
                        #valve_output_device.set_current(int(mA * 1000)) # device expects µA

                        #self.current_valve_percent = self.new_valve_percent
                        prev_error = error

                except Exception as e:
                    print("Control loop error:", e)

            time.sleep(loop_dt)'''



if __name__=="__main__":
    app = QApplication(sys.argv)
    ui = MainUI(valve_output_device)
    ui.show()
    app.exec_()