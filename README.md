# 🔍 Self-Debugging AI Data Analyst

<div align="center">

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white)](https://www.python.org)
[![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)
[![Groq API](https://img.shields.io/badge/LLM-Groq_Cloud-orange?style=flat-square)](https://groq.com)
[![Code Style](https://img.shields.io/badge/code%20style-black-000000?style=flat-square)](https://github.com/psf/black)

**Enterprise-grade, Self-Correcting AI Data Analysis System**  
Transform natural language into SQL queries with automatic error detection and intelligent recovery

[📖 Documentation](#-documentation) • [🚀 Getting Started](#-getting-started) • [✨ Features](#-features) • [🏗️ Architecture](#-architecture)

</div>

---

## 📋 Overview

Self-Debugging AI Data Analyst is a production-ready Python system that empowers users to analyze data through conversational natural language queries. It accepts CSV/Excel files, converts queries into SQLite-compliant SQL using the Groq API, executes them safely, and automatically detects and corrects errors via an intelligent taxonomy-driven self-debugging loop.

**Perfect for:** Data analysts, researchers, business intelligence teams, and anyone seeking to democratize data exploration.

---

## ✨ Features

🔒 **AST-Level SQL Safety**  
Uses `sqlglot` to parse SQL into an Abstract Syntax Tree. Only `SELECT` statements permitted; all destructive operations (`INSERT`, `DELETE`, `DROP`, `ATTACH`) are blocked at the node level.

🔄 **Intelligent Self-Debugging**  
Up to 3 automatic retries with error-classification-driven re-prompting. Each error type has explicit retry/halt rules to minimize wasted API calls.

🎯 **Semantic Validation**  
Detects when SQL executes successfully but contradicts user intent (e.g., user asks for "average" but gets `SUM`).

📊 **Deterministic Auto-Visualization**  
Rule-based chart selection (Line / Bar / Scatter / Histogram) based on DataFrame column types and data characteristics.

📝 **Structured Logging**  
JSON-formatted logs with timestamps, severity levels, and module context for full auditability.

🔐 **Full Type Safety**  
Every function includes strict Python type annotations for enhanced reliability and IDE support.

---

## 🎯 Screenshots

### Dashboard Overview
![Dashboard](assets/1.png)

### Query Analysis & Results
![Query Results](assets/2.png)

### Visualization & Insights
![Visualization](assets/3.png)

---

## 🏗️ Architecture

```
📁 self-debugging-analyst/
├── 🔧 Configuration Files
│   ├── .env                        # GROQ_API_KEY (gitignored)
│   ├── .env.example                # Environment template
│   ├── pyproject.toml              # Ruff, Black, MyPy config
│   ├── requirements.txt            # Python dependencies
│   └── README.md
│
├── 🎨 Frontend Layer
│   └── app/frontend/
│       └── streamlit_app.py        # Interactive web UI
│
├── ⚙️ Backend Core
│   └── app/backend/
│       ├── controller.py           # Main orchestrator (Facade)
│       ├── schema_processor.py     # Pandas → SQLite, NULL handling
│       ├── sql_generator.py        # Groq API → Natural SQL
│       ├── validator.py            # AST safety + semantic checks
│       ├── executor.py             # SQLite execution, row truncation
│       ├── debugger.py             # Retry state machine
│       ├── insight_generator.py    # Groq API → Plain-English insights
│       ├── history.py              # Session history tracking
│       ├── visualizer.py           # Deterministic auto-charting
│       └── exceptions.py           # Error taxonomy
│
├── 🛠️ Utilities
│   └── utils/
│       ├── config.py               # Pydantic configuration
│       ├── response_parser.py      # SQL extraction logic
│       └── logger.py               # JSON structured logging
│
└── ✅ Testing Suite
    └── tests/
        ├── test_debugger.py        # Debugger tests
        ├── test_parser.py          # Parser tests
        ├── test_schema_processor.py
        └── test_validator.py
│   ├── conftest.py             # Shared fixtures
│   ├── test_validator.py       # AST validation tests
│   ├── test_parser.py          # LLM response parsing tests
│   ├── test_debugger.py        # Retry loop + taxonomy tests
│   └── test_schema_processor.py# Data robustness tests
└── data/                       # Manual testing files
```

## Setup

### 1. Install Dependencies

```bash
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env and add your Groq API key:
# GROQ_API_KEY=gsk_your_actual_key_here
```

Get a free API key at [console.groq.com](https://console.groq.com).

### 3. Run Tests

```bash
pip install pytest
python -m pytest tests/ -v
```

### 4. Launch the Application

```bash
streamlit run app/frontend/streamlit_app.py
```

Open `http://localhost:8501` in your browser.

## Error Taxonomy

| Exception | Description | Retry Policy |
|---|---|---|
| `SafetyViolationError` | AST contains forbidden node (DROP, INSERT, etc.) | **Zero retries** — halt immediately |
| `LLMParseError` | LLM returned invalid/empty output | Max 1 retry |
| `SQLSyntaxError` | SQLite rejected syntax | Retry with schema context |
| `SchemaMismatchError` | Column/table does not exist | Retry with stricter schema prompt |
| `RuntimeSQLError` | Division by zero, type mismatch | Max 1 retry |
| `SemanticValidationError` | SQL contradicts user intent | Retry with explicit instruction |

## Configuration

All settings live in `utils/config.py` as Pydantic `BaseSettings`:

| Setting | Default | Description |
|---|---|---|
| `GROQ_API_KEY` | `gsk_placeholder` | Groq Cloud API key |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | LLM model for SQL + insights |
| `MAX_RETRIES` | `3` | Debug loop retry limit |
| `MAX_RESULT_ROWS` | `1000` | Result truncation threshold |
| `MAX_UPLOAD_MB` | `50` | Maximum upload file size |
| `LOG_LEVEL` | `INFO` | Minimum log severity |

## Limitations

- **SQLite only** — the system generates SQLite-specific SQL. Complex analytics (window functions, recursive CTEs) may not work.
- **No authentication** — the Streamlit app is single-user and has no built-in auth.
- **In-memory database** — data is not persisted across Streamlit restarts.
- **Groq rate limits** — heavy usage may hit API rate limits; the retry system minimises wasted calls.

---

## 🚀 Getting Started

### Prerequisites
- ✓ Python 3.10 or higher
- ✓ pip (Python package manager)
- ✓ Groq API key (free at [console.groq.com](https://console.groq.com))

### Quick Start

1. **Clone the repository**
   ```bash
   git clone https://github.com/atharvay774/self-debugging-analyst.git
   cd self-debugging-analyst
   ```

2. **Create a virtual environment**
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up environment variables**
   ```bash
   cp .env.example .env
   # Edit .env and add your GROQ_API_KEY
   ```

5. **Run the application**
   ```bash
   streamlit run app/frontend/streamlit_app.py
   ```

6. **Access the UI**
   - Navigate to `http://localhost:8501` in your web browser

---

## 📖 Documentation

### Project Structure

| Module | Purpose |
|--------|---------|
| `controller.py` | Main orchestrator that coordinates all components |
| `schema_processor.py` | Converts uploaded data into SQLite schema |
| `sql_generator.py` | Uses Groq API to generate SQL from natural language |
| `validator.py` | Validates SQL for safety and semantic correctness |
| `executor.py` | Executes SQL and formats results |
| `debugger.py` | Implements self-correction retry logic |
| `insight_generator.py` | Generates human-readable insights from results |
| `visualizer.py` | Creates appropriate visualizations |

### API Reference

Key classes and their responsibilities:

#### Controller
```python
from app.backend.controller import Controller

controller = Controller()
result = controller.process_query(df, natural_language_query)
```

#### Config
```python
from utils.config import Settings

settings = Settings()
print(settings.GROQ_API_KEY)
print(settings.MAX_RETRIES)
```

---

## 🤝 Contributing

We welcome contributions! Here's how to help:

1. **Fork** the repository
2. **Create** a feature branch (`git checkout -b feature/amazing-feature`)
3. **Commit** your changes (`git commit -m 'Add some amazing feature'`)
4. **Push** to the branch (`git push origin feature/amazing-feature`)
5. **Open** a Pull Request

### Code Quality Standards

- ✅ Follow [PEP 8](https://www.python.org/dev/peps/pep-0008/)
- ✅ Use type hints for all functions
- ✅ Run `ruff check` and `black` before committing
- ✅ Add tests for new functionality
- ✅ Update documentation accordingly

### Running Linting & Formatting

```bash
# Format code
black .

# Lint
ruff check .

# Type check
mypy app/ utils/
```

---

## 📋 Requirements

See [requirements.txt](requirements.txt) for the complete list. Key dependencies:

- **Groq** — LLM API client
- **SQLglot** — SQL parsing and validation
- **Streamlit** — Web UI framework
- **Pandas** — Data manipulation
- **Plotly** — Visualization
- **Pydantic** — Configuration management
- **SQLite3** — Database (included with Python)

---

## ⚙️ Configuration Reference

### Environment Variables

Create a `.env` file in the project root:

```env
# Required
GROQ_API_KEY=gsk_your_key_here

# Optional (defaults shown)
GROQ_MODEL=llama-3.3-70b-versatile
MAX_RETRIES=3
MAX_RESULT_ROWS=1000
MAX_UPLOAD_MB=50
LOG_LEVEL=INFO
```

---

## 🐛 Troubleshooting

### Issue: "GROQ_API_KEY not found"
**Solution:** Ensure `.env` file exists in the project root with a valid Groq API key.

### Issue: "Module not found"
**Solution:** Verify virtual environment is activated and run `pip install -r requirements.txt`

### Issue: Streamlit connection refused
**Solution:** Port 8501 may be in use. Try `streamlit run ... --logger.level=debug`

### Issue: SQL validation errors
**Solution:** Check your data types. The system may need explicit type conversion for certain columns.

---

## 📊 Performance Tips

- 🎯 Keep datasets under 100K rows for optimal performance
- 🎯 Use clear, concise natural language queries
- 🎯 Enable logging to debug complex issues
- 🎯 Cache Streamlit widgets with `@st.cache_data`

---

## 📝 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for full details.

<div align="center">

**MIT License © 2026 Self-Debugging Analyst Contributors**

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction...

See [LICENSE](LICENSE) for complete terms.

</div>

---

## 👨‍💻 Author & Contributors

<div align="center">

### 🌟 Created by

**Atharva Y**

[![GitHub](https://img.shields.io/badge/GitHub-atharvay774-black?style=flat-square&logo=github)](https://github.com/atharvay774)
[![Email](https://img.shields.io/badge/Email-atharvay774%40gmail.com-red?style=flat-square&logo=gmail)](mailto:atharvay774@gmail.com)

**Version:** 1.1.0  
**Python:** 3.10+  
**LLM:** Groq Cloud API (llama-3.3-70b-versatile)

---

### 📮 Get in Touch

- 💬 **Issues:** [GitHub Issues](https://github.com/atharvay774/self-debugging-analyst/issues)
- 📧 **Email:** [atharvay774@gmail.com](mailto:atharvay774@gmail.com)
- 🔗 **GitHub:** [@atharvay774](https://github.com/atharvay774)

---

### 🙏 Acknowledgments

- ✨ [Groq](https://groq.com) for the lightning-fast LLM inference API
- ✨ [Streamlit](https://streamlit.io) for the elegant web UI framework
- ✨ [SQLglot](https://sqlglot.com) for robust SQL parsing
- ✨ The open-source Python community

---

<p align="center">
  <strong>⭐ If you find this project useful, please consider giving it a star!</strong>
</p>

---

**Built with ❤️ by [Atharva Y](https://github.com/atharvay774)**

</div>
