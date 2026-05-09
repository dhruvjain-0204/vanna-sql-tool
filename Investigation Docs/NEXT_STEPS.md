# Next Steps - Getting Started with Vanna SQL Tool

## ✅ Completed
- [x] Virtual environment created
- [x] Dependencies installed
- [x] Setup scripts created
- [x] `.env` file created with credentials from Vanna_sql_tool
- [x] `.env.example` template file created

## 📋 Configuration Steps

### Step 1: Create Environment Configuration File

Create a `.env` file in the project root with the following content:

```env
# Vanna SQL Tool - Environment Configuration

# ============================================
# Anthropic Configuration (Required)
# ============================================
# Get your API key from: https://console.anthropic.com/
ANTHROPIC_API_KEY=your_anthropic_api_key_here

# ============================================
# Pinecone Configuration (Required)
# ============================================
# Get your API key from: https://app.pinecone.io/
PINECONE_API_KEY=your_pinecone_api_key_here
PINECONE_INDEX_NAME=your_index_name_here
PINECONE_ENVIRONMENT=us-east1-gcp
PINECONE_NAMESPACE=

# ============================================
# OpenAI Configuration (Required for Embeddings)
# ============================================
# Get your API key from: https://platform.openai.com/api-keys
OPENAI_API_KEY=your_openai_api_key_here
EMBEDDING_MODEL=text-embedding-3-small

# ============================================
# ClickHouse Configuration (Required)
# ============================================
CLICKHOUSE_HOST=localhost
CLICKHOUSE_PORT=8123
CLICKHOUSE_USER=default
CLICKHOUSE_PASSWORD=your_password_here
CLICKHOUSE_DATABASE=your_database_name

# ============================================
# Application Configuration (Optional)
# ============================================
# Set to "true" to enable SQL execution, "false" for SQL generation only
EXECUTION_MODE=false

# Server configuration
SERVER_HOST=0.0.0.0
SERVER_PORT=8000
```

### Step 2: Configure Environment Variables

Edit the `.env` file and replace the placeholder values with your actual credentials:

#### Required API Keys:
1. **Anthropic API Key** - For Claude LLM
   - Get from: https://console.anthropic.com/
   - Used for: SQL query generation

2. **Pinecone API Key** - For vector database
   - Get from: https://app.pinecone.io/
   - Used for: Storing and retrieving schema documentation

3. **OpenAI API Key** - For embeddings
   - Get from: https://platform.openai.com/api-keys
   - Used for: Converting text to embeddings for Pinecone

#### Required ClickHouse Configuration:
- **CLICKHOUSE_HOST**: Your ClickHouse server hostname/IP
- **CLICKHOUSE_PORT**: Usually 8123 (HTTP) or 9000 (native)
- **CLICKHOUSE_USER**: Database username
- **CLICKHOUSE_PASSWORD**: Database password
- **CLICKHOUSE_DATABASE**: Database name to query

#### Optional Settings:
- **EXECUTION_MODE**: Set to `true` to enable SQL execution, `false` for generation only
- **SERVER_HOST** and **SERVER_PORT**: Web server configuration (defaults are fine)

### Step 3: Configure Tables to Extract

**Windows:**
```bash
copy data\tables_to_extract.txt.example data\tables_to_extract.txt
```

**Linux/Mac:**
```bash
cp data/tables_to_extract.txt.example data/tables_to_extract.txt
```

Then edit `data/tables_to_extract.txt` and list the tables you want to extract schema for (one per line):
```
table1
table2
table3
```

### Step 4: Prepare Documentation (Optional)

If you have additional documentation about your database schema, place it in the `data/` folder. The training pipeline will automatically load and index it.

## 🚀 Running the Application

### Step 5: Activate Virtual Environment

**Windows:**
```bash
venv\Scripts\activate
```

**Linux/Mac:**
```bash
source venv/bin/activate
```

You should see `(venv)` in your terminal prompt.

### Step 6: Run Training Pipeline

This populates Pinecone with your database schema:

```bash
python -m src.training_pipeline
```

This will:
- Connect to ClickHouse
- Extract schema for tables listed in `data/tables_to_extract.txt`
- Generate embeddings and store them in Pinecone
- Load any documentation files from `data/` folder

### Step 7: Start the Server

```bash
python -m src.main
```

The server will start on `http://localhost:8000` (or your configured port).

### Step 8: Access the Web UI

Open your browser and navigate to:
```
http://localhost:8000
```

You should see the Vanna chat interface where you can ask natural language questions and get SQL queries generated.

## 🔍 Troubleshooting

### Common Issues:

1. **Missing API Keys**: Make sure all required API keys are set in `.env`
2. **ClickHouse Connection**: Verify your ClickHouse server is accessible and credentials are correct
3. **Pinecone Index**: Ensure your Pinecone index exists and is accessible
4. **Virtual Environment**: Always activate the virtual environment before running commands

### Verify Configuration:

You can test your configuration by running:
```bash
python -c "from src.config import Config; Config.validate(); print('Configuration valid!')"
```

## 📚 Additional Resources

- Check `README.md` for more detailed information
- Review `src/config.py` to see all available configuration options
- See `src/training_pipeline.py` to understand how schema extraction works

## 🎯 Quick Start Checklist

- [x] Copy `.env.example` to `.env` (Already done - credentials copied from Vanna_sql_tool)
- [x] Fill in all required API keys and credentials in `.env` (Already done)
- [ ] Copy `data/tables_to_extract.txt.example` to `data/tables_to_extract.txt`
- [ ] List your tables in `data/tables_to_extract.txt`
- [ ] (Optional) Add documentation files to `data/` folder
- [ ] Activate virtual environment
- [ ] Run training pipeline: `python -m src.training_pipeline`
- [ ] Start server: `python -m src.main`
- [ ] Open browser to `http://localhost:8000`
