# Data Sources

## 1. τ²-bench (retail domain)
- **Link:** https://github.com/sierra-research/tau2-bench
- **Licence:** MIT (free to use with credit)
- **What's inside:**
  - `db.json`: the store data (customers, products, orders)
  - `policy.md`: the store rules
  - `tasks.json`: 114 customer tasks, each with the expected final database state
- **How we use it:**
  - `db.json` is loaded into PostgreSQL as our store data
  - `policy.md` becomes rules in code and knowledge-base content
  - `tasks.json` is used for evaluation: a simulated customer chats with our agent, then we check the database ends up in the expected state

## 2. Bitext Customer Support Dataset
- **Link:** https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset
- **Licence:** CDLA-Sharing 1.0 (changed copies must keep the same licence)
- **What's inside:** ~27k customer messages; columns `instruction`, `category`, `intent`, `response`, `flags`
- **How we use it:**
  - Evaluate the router: does each `instruction` go to the right agent (`category` / `intent`)?
  - `flags` let us test messy input (typos, slang)
  - `response` texts help seed help-centre articles