"""Manual desktop refresh, launched by the owner's shortcut."""
import time
from desktop_usage import observe
from pc_feed import brief, cache, collect, exchange
from refresh import to_display

def main():
    print('Usage Pulse   |   Refresh now\n')
    print('Reading the Claude and Grok Bot usage panes. Windows may switch briefly.')
    try:
        readings=observe(open_panes=True)
        for slot,reading in readings.items():
            cache(slot,reading,explicit=True)
        print('Desktop readings:',', '.join(readings) if readings else 'none available')
    except Exception:
        print('Could not open the usage panes. Checking stored readings.')
    try:
        payload=exchange(collect())
        print('\nLast reported usage on usage-pulse-hub')
        brief(payload)
        print('\nDisplay transport:',to_display(payload))
        for slot,account in payload['accounts'].items():
            if not account.get('observed_at') or payload['now']-account['observed_at']>1800:
                print(slot,'needs a new reading. Open its Usage pane and run this again.')
        print('\nDone. This window will close in 10 seconds.')
        time.sleep(10)
    except Exception:
        print('usage-pulse-hub could not be reached. The scheduled task will retry.')
        time.sleep(10)

if __name__=='__main__':main()
