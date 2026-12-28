"""Run as the signed-in user every two minutes. Never reset a serial device."""
import json
import os
import time
from pathlib import Path
from pc_feed import collect, exchange, LOCAL

BASE=LOCAL/'UsagePulse'
USB_OK=BASE/'wifi-confirmed'
STATE=BASE/'last-sync.json'

def to_display(snap):
    if USB_OK.exists():return 'wifi'
    port=os.environ.get('USAGE_USB_PORT','').strip()
    serial_number=os.environ.get('USAGE_USB_SERIAL','').strip()
    if not port or not serial_number:return 'usb-disabled'
    try:
        import serial
        import serial.tools.list_ports as ports
        board=next((x for x in ports.comports() if x.device==port and x.vid==0x1a86
                    and x.pid==0x55d3 and x.serial_number==serial_number),None)
        if not board:return 'no-matching-usb'
        with serial.Serial(port=None,baudrate=115200,timeout=.25,write_timeout=1.5) as link:
            link.port=board.device
            link.rts=False
            link.dtr=False
            link.open()
            link.reset_input_buffer()
            link.write(b'STATUS\n')
            time.sleep(.65)
            state=link.read(1024)
            if b'Display:' not in state or b'frames=' not in state:return 'no-reply'
            if b'Hub: configured' in state:
                if b'Feed: hub' in state and b'WiFi: connected' in state:
                    USB_OK.touch()
                    return 'wifi'
                return 'wifi-pending'
            if b'Hub: not configured' not in state:return 'different-app'
            payload=json.dumps(snap,separators=(',',':')).encode()
            if len(payload)>2000:return 'oversized'
            link.write(payload+b'\n')
            time.sleep(.6)
            return 'usb' if b'Snapshot accepted' in link.read(300) else 'usb-pending'
    except Exception:
        return 'usb-unavailable'

def main():
    BASE.mkdir(parents=True,exist_ok=True)
    summary={'time':int(time.time()),'hub':False}
    try:
        try:
            from claude_poll import poll
            summary['claude']=poll()
        except Exception:
            summary['claude']='unavailable'
        reports=collect()
        snap=exchange(reports)
        summary['hub']=True
        summary['sources']=list(reports)
        summary['display']=to_display(snap)
        return 0 if reports else 2
    except Exception as error:
        summary['error']=type(error).__name__
        return 1
    finally:
        temp=STATE.with_suffix('.%d.tmp'%os.getpid())
        temp.write_text(json.dumps(summary),encoding='utf-8')
        os.replace(temp,STATE)
        print(json.dumps(summary))
if __name__=='__main__':
    raise SystemExit(main())
