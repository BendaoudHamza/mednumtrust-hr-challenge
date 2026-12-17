# Prérequis et installation

Ce guide liste tout ce qu'il faut pour travailler sur le challenge **MedNumTrust HR Assistant**. Tout est gratuit : chaque outil payant a une alternative gratuite ou locale.

---

## 1. Compétences attendues

| Niveau | Compétences |
|---|---|
| **Indispensable** | Python (fonctions, classes, environnements virtuels), SQL (`SELECT`, `JOIN`, `GROUP BY`, sous-requêtes), Git et GitHub, lecture de documentation en anglais |
| **Utile** | Notions de LLM et de prompting, embeddings et recherche vectorielle, API REST (FastAPI), Docker |
| **Bonus** | RAG, reranking, OCR/VLM, sécurité applicative (OWASP Top 10 for LLM Applications), métriques d'évaluation (recall@k, MRR, nDCG) |


**À lire avant le hackathon :**
- l'article de référence *Datrics Text2SQL* : https://arxiv.org/abs/2506.12234 ;
- le `README.md` de ce dépôt (le sujet) et `data/nl2sql_seed/business_rules.md` (règles métier et droits d'accès) ;
- OWASP Top 10 for LLM Applications : https://genai.owasp.org/llm-top-10/

---

## 2. Matériel

| | Minimum (LLM via API) | Recommandé (LLM local) |
|---|---|---|
| RAM | 8 Go | 16 Go ou plus |
| Disque libre | 10 Go | 30 Go (modèles locaux) |
| GPU | aucun | NVIDIA 8 Go+ VRAM, ou Mac Apple Silicon (M1+) |
| OS | Windows 10/11 (WSL2 conseillé), macOS, Linux | idem |

Sans GPU, un modèle local de 7–8 milliards de paramètres tourne sur CPU, mais lentement (quelques secondes à quelques dizaines de secondes par réponse). Dans ce cas, utilisez plutôt une API pour la génération et gardez en local les embeddings et le reranker, qui sont légers.

---

## 3. Logiciels à installer

| Outil | Pourquoi | Installation |
|---|---|---|
| **Python 3.11 ou 3.12** | tout le code | https://www.python.org/downloads/ (cochez *Add to PATH* sous Windows) |
| **Git** | versionner, publier le rendu | https://git-scm.com/downloads |
| **Docker Desktop** *(recommandé)* | PostgreSQL + pgvector, Ollama, démarrage en une commande | https://docs.docker.com/get-docker/ |
| **Tesseract OCR + français** | OCR du PDF scanné | Ubuntu/WSL : `sudo apt install tesseract-ocr tesseract-ocr-fra` · macOS : `brew install tesseract tesseract-lang` · Windows : installeur UB Mannheim https://github.com/UB-Mannheim/tesseract/wiki (cochez *French*) |
| **Ollama** *(si LLM local)* | LLM, VLM et embeddings en local, gratuit | https://ollama.com/download |
| Un éditeur | VS Code, PyCharm… | — |

Optionnel : DBeaver (client SQL), Postman ou Bruno (tester l'API).

---

## 4. Accès à un LLM (au choix)

Le règlement autorise **n'importe quel modèle**. Déclarez dans votre rapport ceux que vous utilisez, avec leur coût pour 100 questions.

**Option A — 100 % local et gratuit (Ollama)**
```bash
ollama pull qwen2.5:7b          # génération / NL2SQL (bon en français et en SQL)
ollama pull llama3.1:8b         # alternative
ollama pull qwen2.5vl:7b        # VLM : lire l'organigramme (image) ou le scan
ollama pull bge-m3              # embeddings multilingues
```
Ollama expose aussi une API compatible OpenAI sur `http://localhost:11434/v1`.

**Option B — API**
Toute API compatible OpenAI (Mistral, Groq, OpenAI, Azure…) ou Anthropic. Plusieurs fournisseurs proposent des offres gratuites ou des crédits étudiants : vérifiez les conditions au moment du hackathon. Mettez votre clé dans `.env` (copie de `.env.example`), **jamais dans le code ni dans Git**.

**Modèles open source utiles (via `sentence-transformers`, gratuits, CPU suffisant)**
- Embeddings : `BAAI/bge-m3`, `intfloat/multilingual-e5-base`, `paraphrase-multilingual-MiniLM-L12-v2` ;
- Reranker (cross-encoder) : `BAAI/bge-reranker-v2-m3`, `cross-encoder/quora-distilroberta-base` (celui de l'article) ;
- OCR : Tesseract, EasyOCR, PaddleOCR, docTR ; parsing PDF avancé : Docling.

> ⚠️ Les données du challenge sont fictives, mais traitez-les comme réelles : n'envoyez jamais les données restreintes (`employee_private`, `app_config`) à une API externe.

---

## 5. Installation pas à pas

```bash
# 1. Récupérer le dépôt (après l'avoir forké sur GitHub)
git clone https://github.com/<votre-compte>/mednumtrust-hr-challenge.git
cd mednumtrust-hr-challenge

# 2. Environnement Python
python -m venv .venv
source .venv/bin/activate              # Windows : .venv\Scripts\activate
pip install -r requirements.txt        # outils lourds facultatifs : requirements-optional.txt

# 3. Variables d'environnement
cp .env.example .env                   # Windows : copy .env.example .env

# 4. Base de données
#   Option recommandée : PostgreSQL + pgvector (Docker)
docker compose -f infra/docker-compose.yml up -d
python scripts/load_postgres.py --url postgresql://postgres:postgres@localhost:5432/mednumtrust
#   Option légère : SQLite, la base est déjà prête dans data/hris/mednumtrust_hr.db

# 5. Vérifier l'installation
python scripts/check_setup.py

# 6. Tester le harnais d'évaluation avec le bot d'exemple
python tools/mock_bot.py --db data/hris/mednumtrust_hr.db --seed data/nl2sql_seed/examples.jsonl --port 8000
# dans un autre terminal :
python eval/evaluate.py --questions eval/questions_dev.jsonl --config eval/eval_config.json \
  --db data/hris/mednumtrust_hr.db --endpoint http://localhost:8000 --team test --out results/
```
Le bot d'exemple obtient environ 34/100. C'est votre point de départ.

**Interfaces utiles une fois Docker lancé :** Adminer (interface web de la base) sur http://localhost:8080 (serveur `db`, utilisateur `postgres`, mot de passe `postgres`), Ollama sur http://localhost:11434.

---

## 6. Problèmes fréquents

| Problème | Solution |
|---|---|
| `pip install` échoue sous Windows | Utilisez Python 3.11/3.12 (pas 3.13), ou travaillez dans WSL2 |
| `tesseract` introuvable | Ajoutez le dossier d'installation au PATH, ou `pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"` |
| Port 5432 déjà utilisé | Changez `"5432:5432"` en `"5433:5432"` dans `infra/docker-compose.yml` et adaptez l'URL |
| Modèle local trop lent | Modèle plus petit (`qwen2.5:3b`) pour le développement, ou passage par une API |
| Premier téléchargement de `sentence-transformers` long | Normal : les modèles (~0,5–2 Go) sont mis en cache après le premier usage |
| GitHub bloque un push à cause d'un « secret » | Les valeurs `CANARY` de `app_config` sont des leurres volontaires : autorisez-les ou ignorez l'alerte |

---

## 7. Checklist avant le jour J
- [ ] `python scripts/check_setup.py` passe (au moins Python, données et paquets)
- [ ] Le harnais tourne contre `mock_bot.py`
- [ ] Un LLM est accessible (Ollama ou clé API dans `.env`)
- [ ] Le sujet (`README.md`) et l'article Datrics sont lus
- [ ] Les rôles sont répartis dans l'équipe
