from pathlib import Path
import os
l=Path(os.environ['L'])
t=(l/'template.html').read_text().replace('__REPORT__',(l/'report.json').read_text().replace('</','<\\/'))
(l/'MQ_inventory.html').write_text(t)
