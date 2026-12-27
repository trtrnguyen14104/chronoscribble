# User guide

New workspaces open in English. To change the interface language, open **Settings → Language** and choose an **Interface language**. Chronoscribble saves that choice with the workspace. [Windows quick start](../README.md#quick-start).

## Connect a model

Import, reading, notes, search and manual topics work locally without a model. Set up a model when you want to run **Analyze**.

1. Open **Settings → AI models**.
2. Choose an OpenAI-compatible connection. Enable Jev if you want it to suggest an existing notebook topic. Start Ollama or LM Studio locally before opening its form to discover downloaded models. OpenRouter loads free chat suggestions from its public catalog and refreshes the list daily while Chronoscribble runs. Other providers offer **Load model suggestions** after you enter the URL and key when required. In **Model ID**, search the suggestions or enter your own ID. Native OpenAI, Anthropic and Gemini entries support connection tests in this build.
3. For an OpenAI-compatible connection, choose **Save connection** and review where document text will be sent. **Automatically analyze new documents** is selected by default. Clear it if you prefer to start each analysis yourself. Choose **Test and enable analysis**. The test sends sample data, then enables analysis if verification succeeds. Review and enable analysis again after changing the connection.

Chronoscribble stores sources in the local workspace. On Windows, it protects saved API keys with DPAPI under your Windows account.

When Jev is enabled, the connection test checks both providers. A failed Jev test turns analysis off. Retry the test or disable Jev, save the connection and test again. Older workspaces with Jev enabled need one new test to verify both providers.

New TypeSafe connections use `jev-1.14.0`. You can also choose `jev-1.16.0` or `jev-latest` in **Classifier model**. Existing connections keep their selection. An alias can change the underlying model between runs.

Open **LLM token usage** or **Jev token usage** in **Settings → AI models** to see counts reported by the provider, including connection tests.

## Import and read a document

1. Open a notebook and choose **Add documents**.
2. Select a PDF with a text layer, a Markdown file (`.md` or `.markdown`), or a `.txt` file. You can also paste text and give it a title.
3. Open the imported document and select a term. Choose **Explore concept** to look up the occurrence or create a concept with your notes. **Return to the source** restores your reading position in the same tab.
4. Open **Knowledge graph** to browse topics and concepts. Use notebook search to find a passage. Citations open at their recorded source revision, and source downloads return the original file.

For a first import, paste “MQTT uses a broker to route messages between devices.” Open the saved document, select “MQTT,” and use **Explore concept** to add a note. Then return to the passage or find the note in the knowledge graph.

File uploads show progress while transferring and processing. Choose **Open document** on a completed upload to read it.

PDFs open in their original page layout. Use **Citation text** to select their extracted text. The reader builds a nested outline from recognizable headings without a model. Select a heading to jump to it, or select a reviewed concept under a heading to open its exact quotation. In **Notebook overview**, browse the note hierarchy in **Notes** and open source documents from **Unfiled documents** or their topic.

Select a node in the knowledge graph to center its branch. **By node** shows two generations by default. Choose **1**, **2** or **3** to change how many generations you see. **All nodes** returns to the notebook graph. For wide branches, **Overview** groups ideas by the heading of their first matching passage or by range when headings are unavailable. A stack icon and count identify a display group. These groups leave your topics, citations and concept relationships unchanged.

Select a stack or zoom in over it to see its members. Use the page arrows to browse more items. Select the group name above the graph, zoom out or press **Backspace** to return. Dense trees show fewer generations as space runs out. Select a branch to explore deeper. **F** fits the current view and **Ctrl+K** searches the notebook. The toolbar also opens the details panel, outline, filters, theme and full-screen controls.

The graph suggests a Phosphor symbol for a general subject or a Simple Icons logo for a recognized technology. Use **Change icon** under the focused node or in the topic form to search either collection. **Automatic** clears the override. You can also choose a color when creating or editing a topic. The browser stores these display choices, notebook cover colors and recent document IDs locally. They are separate from the workspace backup.

## Delete a document or notebook

- To delete a document, use the trash button beside it in **Documents** or in the reader. Confirm to remove it, its citations and dependent analysis and diagram versions from the workspace.
- To delete a notebook and all its contents, use the trash button on its card in **Notebooks**, then confirm.

Deletion is permanent. Wait for related jobs to finish or cancel them before deleting. Files you imported from outside the workspace and existing backup archives can still contain the original data.

## Analyze documents

After you enable analysis, use **Analyze** on any saved document. You can change **Automatically analyze new documents** in **Settings → AI models**. If a document has more than 32 chunks and uses a remote model or has Jev enabled, open the document and choose **Analyze** to review the token estimate and confirm the run.

Valid nodes appear in the graph as drafts. Open a node to read its notes and the linked evidence. A dashed relationship indicates a model inference. Use **Edit summary** to keep your own version of the summary.

Analysis groups source sentences into ideas. With Jev enabled, the app sends excerpts to Jev for boundary, grouping and relation decisions. Manual analysis also recovers a draft outline, which can add requests beyond the estimate. Each pair of ideas can have more than one relationship. With Jev off, local similarity and structure guide the boundaries and the primary model makes the remaining decisions. The primary model writes the notes in either mode. [Local embedding setup](development.md#measure-semantic-analysis).

Progress counts batches during classification and accepted notes during writing. After a run the reader shows provider requests, reported token totals and time spent preparing, classifying and writing. Missing usage reports make token totals partial. With automatic language selection, short statements may keep the original sentence under a generated title.

For a remote analysis, expand **Input tokens by stage** to see how much input each model may receive. The app samples the beginning of the document locally. Actual usage can differ, especially for repeated ideas, group summaries, retries and comparisons with other documents in the same topic.

The first run displays validated notes and lists unresolved passages under **Unclassified**. Each table excerpt includes context when available. Select a passage to open its original location. If writing fails before the first note, the graph may show source excerpts as temporary drafts. A quota message can appear after some notes have been saved. Check the provider quota, then use **Retry incomplete chunks** to resume. Use **Cancel analysis** to stop. **Reanalyze** keeps published results until replacement coverage is complete. Older outline runs can still offer **Build nodes from source** or **Refresh nodes from source**.

For PDFs, a citation opens the original page. The reader highlights a table cell when its position is available and displays the exact citation text alongside the page.

Open a concept and select one to three **Relationship hops** to follow its incoming and outgoing connections. The **Hierarchy** option shows its branch. When documents in a topic are analyzed, review cross-document suggestions under **Group ideas across documents** on the topic graph. Approved groups let you open the original notes. A group whose source ownership changed is flagged for renewed review.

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
