# 🧠 ThinkForge — Agentic AI Research

> Turn a question into a structured report, with links to the sources behind it.

## 🧩 How It Works

```
Question
   ↓
🧭 Research Agent     searches, reads the results, and decides whether to search again or stop
   ↓
✍️ Writer             writes the report, citing a source ID after each fact
   ↓
🧐 Fact-Check Agent   checks claims against the sources, and can search for missing evidence
```

The two agents share one loop, `run_agent` in `agents.py`: the model picks a tool, sees the result, and picks again until it answers. Their tools are web search (Tavily) and, in Deep Research Mode, academic papers (OpenAlex). The writer is a single AI request, not an agent.

The searches are limited to 4 for research and 2 for fact checking. A report usually needs 4 to 6 AI requests. Pages are read in parallel.
![Uploading image.png…]()


## ⚡ Features

* 👀 **Visible decisions:** the app lists every search the agents chose to make
* 🔗 **Source tracking:** each page keeps its ID from search to report
* 🧪 **Deep Research Mode:** adds academic papers from OpenAlex
* 🔁 **Backup AI models:** if one is busy, the next is tried
* 🕒 **Background reports:** refresh or close the page and come back with the same link
* ♻️ **Reuse:** a repeated question returns the saved report for up to 6 hours
* 🛡️ **Safe reading:** private network addresses are blocked, page text is treated as data, and agents cannot open addresses of their choice
* 📥 **PDF and Markdown downloads**, including Hindi and Chinese text

## 🖥️ Demo UI

<img width="959" height="412" alt="1" src="https://github.com/user-attachments/assets/b72359c9-b62e-457c-8c19-ff56bc7a4947" />
<img width="953" height="406" alt="3" src="https://github.com/user-attachments/assets/597816b8-ad97-4dbe-97d7-d8ebb02bf028" />
<img width="440" height="383" alt="5" src="https://github.com/user-attachments/assets/4fa8b939-565e-4bf1-a1eb-7ae59949aac0" />
<img width="353" height="362" alt="pipeline" src="https://github.com/user-attachments/assets/975c9575-123b-46e0-b3f9-aa4f3111aace" />
<img width="840" height="352" alt="working1" src="https://github.com/user-attachments/assets/e21b0edf-bf64-48a5-981e-6babb1bccd5f" />
<img width="757" height="400" alt="working 3" src="https://github.com/user-attachments/assets/9ffa2f54-626b-4c77-b5e1-b99c973f299c" />
<img width="761" height="402" alt="working4" src="https://github.com/user-attachments/assets/44ad52cd-abed-49fb-8589-9c9711f43c8a" />
<img width="717" height="412" alt="working5" src="https://github.com/user-attachments/assets/0c74ffb8-af37-4208-a54f-5bc6f022a276" />
<img width="770" height="412" alt="working6" src="https://github.com/user-attachments/assets/5d08f397-a0d8-4ba3-8068-eba93d097ecf" />


---

## ⚙️ Tech Stack

Streamlit, LangChain, OpenRouter, Tavily, OpenAlex, Playwright, BeautifulSoup and pypdf, in Python 3.12 or newer.

## 📦 Installation

```bash
git clone https://github.com/Noyonika16/ThinkForge.git
cd ThinkForge
pip install -r requirements.txt
playwright install chromium
```

Create a `.env` file:

```env
OPENROUTER_API_KEY=your_key_here
TAVILY_API_KEY=your_key_here

# Optional: a paid model is more reliable than the free ones
# OPENROUTER_MODEL=openai/gpt-oss-120b
# Optional: a free OpenAlex key gives a higher daily limit
# OPENALEX_API_KEY=your_key_here
# Optional: reports a day for each visitor on a public site
# REPORTS_PER_DAY=5
```

## ▶️ Run

```bash
streamlit run app.py
python pipeline.py "Fusion energy breakthroughs" --deep
```

## ✅ Test

The tests use fake services, so they need no API keys.

```bash
pip install -r requirements-dev.txt
pytest
```

## ⚠️ Limitations

* The AI can still make mistakes, and so can the fact checker. Check important claims against the links
* Paywalled pages are not read; their search snippet is used instead
* Saved reports and visitor limits are kept in memory, so a restart clears them
* Free AI models are often busy and can be withdrawn at any time

## 👩‍💻 Author

**Noyonika Mukherjee**
B.Tech CSE — AI/ML Enthusiast

---

## 📌 License

This project is open-source and available under the MIT License.

---

⭐ If you found this interesting, consider starring the repo!
