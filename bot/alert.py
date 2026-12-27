"""Opens a GitHub issue in plain words when something needs a person, and closes it when it is fixed."""
import json, os, subprocess
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state.json')
TITLE = {'fuel': 'Fuel prices are not updating', 'gen': 'The generator price is not updating', 'shops': 'Supermarket prices are not updating', 'basket': 'The big basket is not updating',
         'loose': 'Spinneys fresh food prices are not updating', 'bulletin': 'The weekly food prices could not be read', 'loaf': 'The bread price is not updating', 'bread': 'The bread price may have changed', 'wood': 'The price of firewood may have changed', 'rents': 'Rents are not updating', 'rate': 'The dollar rate may have changed',
         'moa_old': 'The ministry stopped publishing food prices', 'gate': 'A new price file was refused'}

FORM = 'https://github.com/Chris14444/addesh-prices/issues/new?template=price.yml'


def gh(*a): return subprocess.run(['gh', *a], capture_output=True, text=True, check=True).stdout


def main():
    S = json.load(open(STATE, encoding='utf-8')); A = S.get('alerts', {})
    opened = {i['title']: i['number'] for i in json.loads(gh('issue', 'list', '--state', 'open', '--limit', '50', '--json', 'number,title'))}
    for k, t in TITLE.items():
        if k in A and t not in opened:
            gh('issue', 'create', '--title', t, '--body', A[k] + '\n\n' + (f'Read it, then type the new price here: {FORM}' if k in ('bread', 'wood') else 'The app keeps showing the last confirmed price with its real date until this is solved.')); print('opened:', t)
        elif k not in A and t in opened and k not in ('bread', 'wood'):
            gh('issue', 'close', str(opened[t]), '--comment', 'Fixed by itself.'); print('closed:', t)
    if [A.pop(k) for k in ('bread', 'wood') if k in A]: json.dump(S, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == '__main__': main()
