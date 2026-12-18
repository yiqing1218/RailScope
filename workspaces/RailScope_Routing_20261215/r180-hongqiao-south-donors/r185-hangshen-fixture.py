import pathlib,sys
P=pathlib.Path(__file__).parent
code=sys.argv[1];assert code in ('G7585','D3141')
f=P/'r182-g7503-fixture.py'
s=f.read_text('utf-8-sig').replace('G7503',code).replace('r182-g7503-exact-tail',('r186-D3141-exact-huian' if code=='D3141' else 'r184-'+code+'-exact-core')).replace('r182-g7503-native','r185-'+code+'-native').replace('r182-g7503-fixture.py','r185-hangshen-fixture.py')
exec(compile(s,str(f),'exec'),{'__file__':__file__,'__name__':'__main__'})
