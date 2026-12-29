"""Run a bounded procedural exploration over declared synthetic texts."""
import json

from nexus.local_lab import LocalLab
from nexus.process.local_retrieval import explore_local_requirements

lab = LocalLab()
lab.add("acesso.txt", "liberação requer registro.")
lab.add("controle.txt", "registro requer validação.")
lab.add("compras.txt", "compra requer orçamento.")
print(json.dumps(explore_local_requirements(lab, "liberação").to_dict(), ensure_ascii=False, indent=2))
