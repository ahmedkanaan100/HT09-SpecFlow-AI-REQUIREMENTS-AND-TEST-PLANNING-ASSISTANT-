# SmartTherm T2 — Firmware Requirements

## 1 Overview
SmartTherm T2 is a wall-mounted thermostat for apartments. This page lists the requirements for firmware 3.x.

> **Note:** requirements marked *(stretch)* should be treated as nice-to-have.

## 2 Control
* The thermostat shall hold the room temperature within ±0.5 °C of the set point.
* The thermostat shall switch the heating off when a window-open event is reported by a paired sensor.
* The user must be able to set a weekly schedule with at least four periods per day.
* Schedules should be editable from the mobile app *(stretch)*.

## 3 Connectivity
1. The device shall reconnect to Wi-Fi automatically after a network outage.
2. Firmware updates must be signed, and the device must reject an update whose signature is invalid.
3. The device shall continue to follow the last schedule while it is offline.

## 4 Safety
The thermostat shall enter frost protection mode, keeping the room above 7 °C, if no schedule is set.
If the internal temperature sensor fails, the thermostat must turn the heating off and display error code E3.
Can the frost threshold be configured by installers? TBD.

## 5 Display
The display should dim after 30 s without user input.
Battery level will be shown on the home screen.
