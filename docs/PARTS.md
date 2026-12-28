# Parts and first power-up

The round display is a complete development board. The microcontroller, display, touch controller and USB programmer are all on the same board. A basic desk build needs no soldering, breadboard or wiring harness.

## USB desk build

| Qty | Part | Why it matters |
| --- | --- | --- |
| 1 | [Waveshare ESP32-S3-Touch-LCD-2.8C](https://docs.waveshare.com/ESP32-S3-Touch-LCD-2.8C) | Choose the **round 2.8-inch capacitive touch** version. Its 480 × 480 panel, ST7701 display controller, GT911 touch controller, 16 MB flash and 8 MB PSRAM match the firmware. Other Waveshare displays can use different pins or drivers. |
| 1 | USB data cable with a USB-C plug at the display | Choose USB-A or USB-C at the computer end to fit its port. A cable that only charges can light the screen while leaving the helper unable to find it. |
| 1 | Existing Windows x64 PC or Mac | Provides USB power and runs the [companion](COMPANION.md) in the signed-in desktop session. Internet access is needed for the selected providers. The computer must stay awake for updates. |
| Optional | Desk stand or enclosure | A small printed cradle works well. Leave clearance for the cable, boot and reset buttons, airflow and the touch surface. Keep metal clear of the antenna when using Wi-Fi. |

The integrated USB-to-serial circuit handles programming. The artwork and settings fit on the board. You can leave the microSD slot and battery connector empty. The firmware uses a 3 MiB app partition within the 16 MB flash.

## Optional always-on Wi-Fi build

Use this arrangement for a standalone desk display that keeps updating when a laptop sleeps.

| Qty | Add or reuse | Purpose |
| --- | --- | --- |
| 1 | Stable 5 V USB power source | Powers the display when unplugged from the computer. Retain the data cable for setup and future firmware updates. |
| 1 | 2.4 GHz Wi-Fi network | The ESP32 must be able to reach the Linux host on the private LAN. A guest network with client isolation can block the connection. |
| 1 | Always-on Linux computer with a user session and internet | Runs the hub and selected collectors. An existing mini PC is sufficient for this design. It can connect via Ethernet. Grok Bot needs its own signed-in graphical X11 session. |

The PC-side project observer is optional. It supplies activity and Git events for projects on that computer. The Linux hub can continue collecting subscriptions if that observer goes offline.

## Connect the board

1. Look at the [manufacturer’s board diagram](https://docs.waveshare.com/ESP32-S3-Touch-LCD-2.8C). **Item 18, USB TO UART Type-C**, is the programming, debugging and power port. It uses the onboard CH343P bridge. Start there. The other USB-C connector has a different purpose.
2. Plug the data cable directly into the computer. Check for a new COM port on Windows or a new `/dev/cu.*` device on macOS. Unplug and replug once to identify it if other USB devices are connected.
3. Back up any existing application you want to keep before loading the [firmware](../README.md#compile-and-connect-the-display). Check the model, port and flash size. A new board may ship with a factory demo.
4. After flashing, an unconfigured board displays the five pets with **DEMO** readings. Try tapping one and returning to the overview. Open **Settings → Accounts** to choose which pets to show.
5. For the USB build, leave the cable attached, open the companion and select that port. Use **Test USB**. For the Wi-Fi build, follow the [hub instructions](../README.md#use-the-server-meters) and provision the display privately.

If the screen lights up but the board does not appear, check the cable and connector first. Close other serial monitors. The companion checks for a unique serial number and a compatible firmware reply. A blank or duplicate USB serial needs attention before pairing.

See also [Waveshare’s specifications and model options](https://www.waveshare.com/product/mcu-tools/esp32-s3-touch-lcd-2.8c.htm) and [the board pin map](https://www.waveshare.com/wiki/ESP32-S3-Touch-LCD-2.8-C).
