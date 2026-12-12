# User guide

New workspaces open in English. To change the interface language, open **Settings → Language** and choose an **Interface language**. Chronoscribble saves that choice with the workspace. [Windows quick start](../README.md#quick-start).

## Connect a model

Import, reading, notes, search and manual topics work locally without a model. Set up a model when you want to run **Analyze**.

1. Open **Settings → AI models**.
2. Choose an OpenAI-compatible connection. Enable Jev if you want it to suggest an existing notebook topic. Start Ollama or LM Studio locally before opening its form to discover downloaded models. OpenRouter loads free chat suggestions from its public catalog and refreshes the list daily while Chronoscribble runs. Other providers offer **Load model suggestions** after you enter the URL and key when required. In **Model ID**, search the suggestions or enter your own ID. Native OpenAI, Anthropic and Gemini entries support connection tests in this build.
3. For an OpenAI-compatible connection, choose **Save connection** and review where document text will be sent. **Automatically analyze new documents** is selected by default. Clear it if you prefer to start each analysis yourself. Choose **Test and enable analysis**. The test sends sample data, then enables analysis if verification succeeds. Review and enable analysis again after changing the connection.

Chronoscribble stores sources in the local workspace. On Windows, it protects saved API keys with DPAPI under your Windows account.

Open **LLM token usage** or **Jev token usage** in **Settings → AI models** to see counts reported by the provider, including connection tests.

## Import and read a document

1. Open a notebook and choose **Add documents**.
2. Select a PDF with a text layer, a Markdown file (`.md` or `.markdown`), or a `.txt` file. You can also paste text and give it a title.
3. Open the imported document and select a term. Choose **Explore concept** to look up the occurrence or create a concept with your notes. **Return to the source** restores your reading position in the same tab.
4. Open **Knowledge graph** to browse topics and concepts. Use notebook search to find a passage. Citations open at their recorded source revision, and source downloads return the original file.

For a first import, paste “MQTT uses a broker to route messages between devices.” Open the saved document, select “MQTT,” and use **Explore concept** to add a note. Then return to the passage or find the note in the knowledge graph.

File uploads show progress while transferring and processing. Choose **Open document** on a completed upload to read it.

PDFs open in their original page layout. Use **Citation text** to select their extracted text. The reader builds a nested outline from recognizable headings without a model. Select a heading to jump to it, or select a reviewed concept under a heading to open its exact quotation. In **Notebook overview**, browse the note hierarchy in **Notes** and open source documents from **Unfiled documents** or their topic.

Select a node in the knowledge graph to center its branch and see up to two levels of descendants. Turn on **Show all** to keep the notebook graph visible while you open items. **Overview** returns to the notebook root. Use the canvas toolbar to switch between light and dark, open full screen, or bring up the details panel and outline.

## Delete a document or notebook

- To delete a document, use the trash button beside it in **Documents** or in the reader. Confirm to remove it, its citations and dependent analysis and diagram versions from the workspace.
- To delete a notebook and all its contents, use the trash button on its card in **Notebooks**, then confirm.

Deletion is permanent. Wait for related jobs to finish or cancel them before deleting. Files you imported from outside the workspace and existing backup archives can still contain the original data.

## Analyze documents

After you enable analysis, use **Analyze** on any saved document. You can change **Automatically analyze new documents** in **Settings → AI models**. If a document has more than 32 chunks and uses a remote model or has Jev enabled, open the document and choose **Analyze** to review the token estimate and confirm the run.

Valid nodes appear in the graph as drafts. Open a node to read its notes and the linked evidence. A dashed relationship indicates a model inference. Use **Edit summary** to keep your own version of the summary.

With a permitted Jev connection enabled in Settings, **Analyze** and **Reanalyze** may send short excerpts to Jev to recover the outline. The primary model extracts concepts. Open items in **Draft outline** to jump to their original source. **Needs review** marks an uncertain boundary or parent.

The analysis panel shows incomplete chunks and their errors. Drafts from explicit source headings and tables can appear while model analysis is still running. For an older incomplete run, **Build nodes from source** recovers these drafts locally. Use **Retry incomplete chunks** to resume model work or **Cancel analysis** to stop. **Reanalyze** uses the saved document and keeps each old result until its complete replacement is available.

For PDFs, a citation opens the original page. The reader highlights a table cell when its position is available and displays the exact citation text alongside the page.

The graph starts at the notebook root and its main branches. Open a concept to see it and its direct children clearly. The next level fades slightly, and deeper nodes can be explored by going down another level or selecting **Show all nodes**. Use **Go to parent branch** to move up. If an older incomplete source has comparison drafts, **Refresh nodes from source** rebuilds their contents and hierarchy locally. For pasted Markdown, use **Citation text** to select an exact range and **Formatted Markdown** to return to the reading view.

## Export a diagram

Open **Diagrams** and generate a scene from selected concepts and relationships. Save a version, then export it as SVG or PNG. A diagram scoped to a document requires completed extraction data already in the workspace.

## Back up or restore a workspace

In **Settings → Workspace data**, choose **Create full backup**, then **Download backup**. The ZIP includes the SQLite snapshot, referenced source files, and saved diagrams with their renderer assets. The ZIP limit is 256 MiB. Workspace files and ZIP backups are unencrypted.

To restore, choose **Choose ZIP file**, review the validation summary, and confirm replacement of the active workspace. Chronoscribble keeps the previous workspace in a sibling rollback directory. The first launch of a supported older workspace also saves a `workspace.before-migration-*.sqlite` snapshot next to its active database. Keep the source blobs with that snapshot. After restore, re-enter any required API key and choose **Test and enable analysis** again. [Supported formats](runtime-v0.2.md#workspace-and-backup-formats).

## Workspace settings

Set these environment variables in the shell before starting Chronoscribble. [Example configuration](../.env.example).

| Variable                 | Default                 | Purpose                                                                                                                      |
| ------------------------ | ----------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `CHRONOSCRIBBLE_DATA_DIR` | `.chronoscribble-python` | Directory for the launcher, SQLite database, source blobs, and artifacts. Relative paths resolve from the current directory. |
| `CHRONOSCRIBBLE_PORT`     | `32141`                 | HTTP port on `127.0.0.1`.                                                                                                    |

By default, Chronoscribble reopens an existing `.omniscribe-python` workspace if `.chronoscribble-python` does not exist. The former `OMNISCRIBE_DATA_DIR` and `OMNISCRIBE_PORT` variables still work as fallbacks for existing launch scripts.

```powershell
$env:CHRONOSCRIBBLE_DATA_DIR = '.test-workspace\my-notebook'
$env:CHRONOSCRIBBLE_PORT = '32142'
.\.venv\Scripts\python.exe -m apps.local
```

Open the launcher in the selected workspace. Press **Ctrl+C** in the service terminal to stop Chronoscribble. Keep workspace directories and backups out of Git.

## Troubleshooting

| Symptom                                          | What to do                                                                                              |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------- |
| Launcher expired or was already used             | Reload the tab with the active session, or restart Chronoscribble and open the newly printed launcher path. |
| The service starts in API-only mode             | Run `npm run build` from the repository root and restart the service to get the launcher path.        |
| The port is in use                               | Stop the other service if it is yours, or set `CHRONOSCRIBBLE_PORT` to an available port before restarting. |
| Analyze asks for verification or permission       | Follow [Connect a model](#connect-a-model) and retry Analyze from the document.                          |
| A scanned PDF has no text layer                  | Run OCR to add selectable text, or import the extracted text as Markdown or TXT.                        |
