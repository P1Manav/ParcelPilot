# AI Tool Usage

For this assessment, I used the **Antigravity IDE** environment, powered by **Gemini 3.1 Pro**.

Specifically:
- **Code Generation & Architecture**: I used the Antigravity agent to design the overall folder structure, write the Python backend (FastAPI, LiteLLM, ChromaDB, Supabase SQL), and construct the ReAct tool-calling loop.
- **UI/UX Design**: I used the **Stitch MCP** (Google Stitch) integration to generate professional B2B UI screens ("Slate Protocol" design system) directly from natural language prompts, which served as the reference for the Next.js components.
- **Frontend Implementation**: The React components (ChatInterface, AdminDashboard, Timeline) were written by the agent referencing the Stitch designs, using Tailwind CSS.
- **Evaluation**: The 18 regression test cases and the automated evaluator script were conceptualised and generated entirely by the AI.

The entire project was built end-to-end within the agentic IDE, with the agent autonomously handling file creation, dependency management, bash commands, and code logic.
