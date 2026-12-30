import batch as b
print(b.read(b.Q/'progress.json'))
print(b.mqget(b.Q/'batch.log').decode()[-700:])
if b.present(b.Q/'exception.log'):print(b.mqget(b.Q/'exception.log').decode()[-800:])
