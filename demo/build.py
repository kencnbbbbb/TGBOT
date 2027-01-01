"""Build a self-contained offline demo using only project-owned demo assets."""
from pathlib import Path
import base64,json
root=Path(__file__).resolve().parent
photos=["data:image/jpeg;base64,"+base64.b64encode((root.parent/"frontend"/f"{i}.jpg").read_bytes()).decode() for i in range(6)]
html=(root/"index.template.html").read_text()
html=html.replace("/*STYLE*/",(root/"style.css").read_text()).replace("/*PHOTOS*/",json.dumps(photos)).replace("/*SCRIPT*/",(root/"model.js").read_text()+"\n"+(root/"ui.js").read_text())
(root/"Store_demo.html").write_text(html)
print(root/"Store_demo.html")
