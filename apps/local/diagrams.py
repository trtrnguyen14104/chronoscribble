import json

from .contracts import AppError, DEFAULTS, Reply, compact, match_revision, new_id, require, stamp
from .scene import FONT_VERSION, TEMPLATE_VERSION, layout, node_height, render
from .sources import sha256


def labels(names, lang):
    return names.get(lang, names.get("vi", names.get("en", "")))


class Diagrams:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        self.handlers = {
            "listDiagrams": self.list_diagrams,
            "getDiagram": lambda _, p, __: self.metadata(p["notebookId"], p["diagramId"]),
            "listDiagramVersions": self.list_versions,
            "getDiagramVersion": lambda _, p, __: self.version(p["notebookId"], p["diagramId"], p["diagramVersionId"]),
            "createDiagram": self.create,
            "saveDiagramVersion": self.save,
            "previewDiagramUpdate": self.preview,
            "promoteDiagramPreview": self.promote,
            "layoutDiagramScene": self.relayout,
            "exportDiagram": self.export,
        }

    def projection(self, notebook, scope, lang):
        kind = scope["kind"]
        topic_rows = []
        if kind == "source":
            source_ids = [scope["sourceId"]]
        elif kind == "sources":
            source_ids = scope["sourceIds"]
        elif kind == "topic":
            topics = [scope["topicId"]]
            self.app.content.topic(notebook, topics[0])
            if scope["includeDescendants"]:
                for parent in topics:
                    children = self.store.all("SELECT id FROM topics WHERE notebook_id=? AND parent_id=? "
                                              "AND status='active' ORDER BY id", notebook, parent)
                    topics.extend(row[0] for row in children if row[0] not in topics)
            topic_rows = [self.app.content.topic(notebook, identifier) for identifier in topics]
            source_ids = list(dict.fromkeys(source for topic in topic_rows for source in topic["sourceIds"]))
        else:
            source_ids = []

        sources = [self.app.sources.source(notebook, source) for source in source_ids]
        missing = [source["title"] for source in sources if source["status"] != "ready" or not self.store.one("""
            SELECT 1 FROM extraction_drafts d,json_each(d.payload_json,'$.sourceRevisionIds') r
            WHERE d.notebook_id=? AND r.value=? AND json_extract(d.payload_json,'$.complete')=1
            UNION ALL
            SELECT 1 FROM chunks k LEFT JOIN study_chunks s ON s.chunk_id=k.id
            WHERE k.source_revision_id=? GROUP BY k.source_revision_id
            HAVING COUNT(*)=SUM(CASE WHEN s.state='complete' THEN 1 ELSE 0 END)
        """, notebook, source.get("activeRevisionId"), source.get("activeRevisionId"))]
        require(not missing, 422, "INCOMPLETE_COVERAGE",
                "Analyze or exclude these sources before creating this diagram: " + ", ".join(missing)[:400])
        revisions = [source["activeRevisionId"] for source in sources]
        evidence = {row["id"]: dict(row) for row in self.store.all(
            "SELECT e.*,c.source_revision_id FROM evidence e JOIN chunks c ON c.id=e.chunk_id WHERE e.notebook_id=? ORDER BY e.id",
            notebook,
        )}

        active = {row[0] for row in self.store.all(
            "SELECT active_revision_id FROM sources WHERE notebook_id=? AND status='ready'", notebook)}

        def allowed(ids):
            return bool(ids) and all(identifier in evidence and
                                     evidence[identifier]["source_revision_id"] in (active if kind == "selection" else revisions)
                                     for identifier in ids)

        explicit = {concept for topic in topic_rows for concept in topic["conceptIds"]}
        selected = []
        for row in self.store.all("SELECT id FROM concepts WHERE notebook_id=? AND status='active' ORDER BY id", notebook):
            concept = self.app.content.concept(notebook, row[0])
            if kind == "selection":
                included = concept["id"] in scope["conceptIds"]
            else:
                included = (concept["id"] in explicit or any(allowed(item["evidenceIds"]) for item in concept["contents"])
                            or any(allowed([identifier]) for identifier in concept["mentionEvidenceIds"]))
            if included:
                selected.append(concept)
        if kind == "selection":
            require(len(selected) == len(scope["conceptIds"]), 422, "INVALID_SCOPE",
                    "Every selected concept must be active in this notebook.")
        require(0 < len(selected) <= DEFAULTS["diagram"]["initialVisibleConceptBudget"], 422,
                "SCENE_BUDGET", "Choose a scope with between 1 and 40 concepts.")
        selected_ids = {concept["id"] for concept in selected}
        relations = []
        for row in self.store.all("SELECT * FROM relations WHERE notebook_id=? ORDER BY id", notebook):
            left, right = row["from_concept_id"], row["to_concept_id"]
            if not {left, right} <= selected_ids or (kind == "selection" and row["id"] not in scope["relationIds"]):
                continue
            relation = self.app.content.relation_view(notebook, row)
            relation["claims"] = [claim for claim in relation["claims"] if claim["reviewStatus"] != "rejected" and (
                (kind == "selection" and not claim["evidenceIds"]) or allowed(claim["evidenceIds"])
                or (claim["origin"] == "user" and {left, right} <= explicit)
            )]
            if relation["claims"]:
                relations.append(relation)
        if kind == "selection":
            require(len(relations) == len(scope["relationIds"]), 422, "INVALID_SCOPE",
                    "Selected relations must have both endpoints in the selection.")

        nodes = []
        for concept in selected:
            contents = [item for item in concept["contents"] if not item.get("needsSourceReview")
                        and item["reviewStatus"] != "rejected" and (kind == "selection" or allowed(item["evidenceIds"])
                        or (item["origin"] == "user" and concept["id"] in explicit))]
            content = next((item for item in contents if item["id"] == concept.get("preferredContentId")), None)
            content = content or next((item for item in contents if item["lang"] == lang and item["reviewStatus"] == "accepted"), None)
            content = content or next((item for item in contents if item["lang"] == lang), None)
            content = content or next(iter(contents), None)
            identifier = concept["id"]
            node = {"id": identifier, "kind": "concept", "conceptId": identifier, "x": 0, "y": 0,
                    "width": 300, "height": 200, "pinned": False, "collapsed": False, "styleToken": "concept",
                    "label": labels(concept["names"], lang) or (content["name"] if content else ""),
                    "summary": content["summary"] if content else "",
                    "evidenceIds": content["evidenceIds"] if content else [
                        item for item in concept["mentionEvidenceIds"] if allowed([item])
                    ],
                    "contentStatusSnapshot": content["contentStatus"] if content else "mentioned_only",
                    "reviewStatusSnapshot": content["reviewStatus"] if content else "pending"}
            node["height"] = node_height(node)
            nodes.append(node)
        edges = []
        for relation in relations:
            claims = relation["claims"]
            origins = {claim["origin"] for claim in claims}
            edges.append({"id": relation["id"], "kind": "relation", "relationId": relation["id"],
                          "fromNodeId": relation["fromConceptId"], "toNodeId": relation["toConceptId"],
                          "label": labels(relation["labels"], lang), "styleToken": "relation", "waypoints": [],
                          "evidenceIds": list(dict.fromkeys(item for claim in claims for item in claim["evidenceIds"])),
                          "typeSnapshot": relation["type"], "originSnapshot": next(iter(origins)) if len(origins) == 1 else "mixed",
                          "reviewStatusSnapshot": "accepted" if all(c["reviewStatus"] == "accepted" for c in claims) else "pending"})
        used = list(dict.fromkeys(item for element in [*nodes, *edges] for item in element["evidenceIds"]))
        if kind == "selection":
            revisions = list(dict.fromkeys(evidence[item]["source_revision_id"] for item in used))
            for revision in revisions:
                require(self.store.one("SELECT 1 FROM source_revisions r JOIN sources s ON s.id=r.source_id "
                                       "WHERE r.id=? AND s.status='ready'", revision), 409,
                        "MISSING_DEPENDENCY", "Selection contains unavailable source evidence.")
        states = [dict(self.store.one("SELECT s.id,s.active_revision_id,s.status FROM source_revisions r "
                                      "JOIN sources s ON s.id=r.source_id WHERE r.notebook_id=? AND r.id=?", notebook, revision))
                  for revision in revisions]
        dependency = {"scope": scope, "sources": [[s["id"], s["activeRevisionId"], s["status"]] for s in sources],
                      "sourceStates": states, "topics": topic_rows, "concepts": selected, "relations": relations,
                      "evidence": [evidence[item] for item in used], "fontVersion": FONT_VERSION,
                      "templateVersion": TEMPLATE_VERSION}
        return nodes, edges, sorted(revisions), sha256(compact(dependency))

    def metadata(self, notebook, diagram):
        row = self.store.one("SELECT * FROM diagrams WHERE notebook_id=? AND id=?", notebook, diagram)
        require(row, 404, "NOT_FOUND", "Diagram not found.")
        scope, status = json.loads(row["scope_json"]), row["status"]
        current = row["current_version_id"]
        if current and status != "redacted":
            latest = self.version(notebook, diagram, current)
            try:
                current_fingerprint = self.projection(notebook, scope, latest["scene"]["displayLang"])[3]
                status = "ready" if current_fingerprint == latest["dependencyFingerprint"] else "stale"
            except AppError:
                status = "missing_dependency"
        return {"id": diagram, "notebookId": notebook, "name": row["name"], "scope": scope,
                **({"goal": row["goal"]} if row["goal"] else {}), **({"currentVersionId": current} if current else {}),
                "status": status, "revision": row["revision"], "createdAt": row["created_at"]}

    def version(self, notebook, diagram, version):
        row = self.store.one("SELECT * FROM diagram_versions WHERE notebook_id=? AND diagram_id=? AND id=?",
                             notebook, diagram, version)
        require(row, 404, "NOT_FOUND", "Diagram version not found.")
        return {"id": version, "diagramId": diagram, "version": row["version"],
                "inputGraphRevision": row["input_graph_revision"],
                "sourceRevisionIds": [item[0] for item in self.store.all(
                    "SELECT source_revision_id FROM diagram_version_sources WHERE diagram_version_id=? ORDER BY source_revision_id", version,
                )], "scopeSnapshot": json.loads(row["scope_snapshot_json"]),
                "dependencyFingerprint": row["dependency_fingerprint"], "scene": json.loads(row["scene_json"]),
                "redacted": bool(row["redacted"]), "createdAt": row["created_at"],
                **({"goalSnapshot": row["goal_snapshot"]} if row["goal_snapshot"] else {})}

    def list_diagrams(self, request, p, _):
        notebook = p["notebookId"]
        rows = self.store.all("SELECT id FROM diagrams WHERE notebook_id=? ORDER BY created_at DESC,id", notebook)
        return self.app.page([self.metadata(notebook, row[0]) for row in rows], request)

    def list_versions(self, request, p, _):
        notebook, diagram = p["notebookId"], p["diagramId"]
        self.metadata(notebook, diagram)
        rows = self.store.all("SELECT id FROM diagram_versions WHERE notebook_id=? AND diagram_id=? ORDER BY version DESC",
                              notebook, diagram)
        return self.app.page([self.version(notebook, diagram, row[0]) for row in rows], request)

    def insert(self, notebook, diagram, version):
        scene = version["scene"]
        require(self.app.contract.validates({"$ref": "domain.schema.json#/$defs/Scene"}, scene),
                422, "INVALID_SCENE", "Scene does not match the contract.")
        render(scene, "svg")
        identifier = new_id()
        ordinal = self.store.one("SELECT COALESCE(MAX(version),0)+1 FROM diagram_versions WHERE diagram_id=?", diagram)[0]
        self.store.run("INSERT INTO diagram_versions VALUES (?,?,?,?,?,?,?,?,?,0,?)",
                       identifier, notebook, diagram, ordinal, version["inputGraphRevision"], compact(version["scopeSnapshot"]),
                       version.get("goalSnapshot"), version["dependencyFingerprint"], compact(scene), stamp())
        self.store.db.executemany("INSERT INTO diagram_version_sources VALUES (?,?,?)",
                                  ((notebook, identifier, item) for item in version["sourceRevisionIds"]))
        self.store.run("UPDATE diagrams SET current_version_id=?,status='ready',revision=revision+1 "
                       "WHERE notebook_id=? AND id=?", identifier, notebook, diagram)
        return self.version(notebook, diagram, identifier)

    def create(self, _, p, body):
        notebook, diagram = p["notebookId"], new_id()
        graph = body["inputGraphRevision"]
        require(graph == self.store.notebook(notebook)["graphRevision"], 409, "STALE_VERSION", "Reload the graph before generating.")
        nodes, edges, revisions, fingerprint = self.projection(notebook, body["scope"], body["displayLang"])
        self.store.run("INSERT INTO diagrams VALUES (?,?,?,?,?,'draft',NULL,1,?)",
                       diagram, notebook, body["name"], body.get("goal"), compact(body["scope"]), stamp())
        scene = layout({"schemaVersion": 2, "template": body["template"], "displayLang": body["displayLang"],
                        "fontVersion": FONT_VERSION, "templateVersion": TEMPLATE_VERSION, "nodes": nodes, "edges": edges,
                        "viewport": {"x": 0, "y": 0, "zoom": 1}})
        version = self.insert(notebook, diagram, {"inputGraphRevision": graph, "sourceRevisionIds": revisions,
                              "scopeSnapshot": body["scope"], "goalSnapshot": body.get("goal"),
                              "dependencyFingerprint": fingerprint, "scene": scene})
        job = self.app.sources.new_job("diagram_generate", notebook, body)
        self.app.sources.finish_job(job, {"kind": "diagram", "version": version})
        return Reply({"diagram": self.metadata(notebook, diagram), "job": self.app.sources.job(job)}, 202)

    def current(self, request, p):
        notebook, diagram = p["notebookId"], p["diagramId"]
        metadata = self.metadata(notebook, diagram)
        match_revision(request.headers.get("If-Match"), metadata["revision"])
        return metadata, self.version(notebook, diagram, metadata.get("currentVersionId"))

    def save(self, request, p, body):
        _, previous = self.current(request, p)
        require(body["inputGraphRevision"] == previous["inputGraphRevision"]
                and sorted(body["sourceRevisionIds"]) == previous["sourceRevisionIds"], 409,
                "STALE_VERSION", "Save edits against the displayed saved version.")
        scene, old = body["scene"], previous["scene"]
        require(all(scene[field] == old[field] for field in ("template", "displayLang")), 422, "INVALID_SCENE",
                "Use update preview to change the semantic projection.")
        for name, fields in {
            "nodes": ("kind", "conceptId", "evidenceIds", "contentStatusSnapshot", "reviewStatusSnapshot"),
            "edges": ("kind", "relationId", "fromNodeId", "toNodeId", "evidenceIds", "typeSnapshot", "originSnapshot", "reviewStatusSnapshot"),
        }.items():
            old_map = {item["id"]: item for item in old[name]}
            new_map = {item["id"]: item for item in scene[name]}
            require(len(new_map) == len(scene[name]) and new_map.keys() == old_map.keys()
                    and all(item.get(key) == old_map[identifier].get(key) for identifier, item in new_map.items() for key in fields),
                    422, "INVALID_SCENE", "Scene edits cannot change canonical references or review badges.")
        return Reply(self.insert(p["notebookId"], p["diagramId"], {**previous, "scene": scene}), 201)

    def preview(self, request, p, body):
        notebook = p["notebookId"]
        diagram, previous = self.current(request, p)
        graph = body["inputGraphRevision"]
        require(graph == self.store.notebook(notebook)["graphRevision"], 409,
                "STALE_VERSION", "Reload the graph before updating.")
        nodes, edges, revisions, fingerprint = self.projection(notebook, diagram["scope"], previous["scene"]["displayLang"])
        pinned = {node["conceptId"]: node for node in previous["scene"]["nodes"] if node["pinned"] and "conceptId" in node}
        for node in nodes:
            old = pinned.get(node["conceptId"])
            if old:
                node.update({key: old[key] for key in ("x", "y", "width", "pinned")})
                node["height"] = max(old["height"], node_height(node))
        scene = layout({**previous["scene"], "nodes": nodes, "edges": edges})
        version = {**previous, "id": new_id(), "version": previous["version"] + 1, "inputGraphRevision": graph,
                   "dependencyFingerprint": fingerprint, "sourceRevisionIds": revisions, "scene": scene, "createdAt": stamp()}
        job = self.app.sources.new_job("diagram_update", notebook, body)
        self.app.sources.finish_job(job, {"kind": "diagram", "version": version})
        return Reply(self.app.sources.job(job), 202)

    def promote(self, request, p, body):
        notebook, diagram_id = p["notebookId"], p["diagramId"]
        diagram, previous = self.current(request, p)
        row = self.store.one("SELECT result_json FROM jobs WHERE id=? AND notebook_id=? AND kind='diagram_update' "
                             "AND state='succeeded'", body["jobId"], notebook)
        require(row, 404, "NOT_FOUND", "Update preview not found.")
        version = json.loads(row[0])["version"]
        require(version["diagramId"] == diagram_id and version["version"] == previous["version"] + 1
                and self.projection(notebook, diagram["scope"], version["scene"]["displayLang"])[3] == version["dependencyFingerprint"],
                409, "STALE_VERSION", "Create a fresh update preview.")
        return self.insert(notebook, diagram_id, version)

    def relayout(self, _, p, body):
        self.metadata(p["notebookId"], p["diagramId"])
        return layout(body["scene"])

    def export(self, _, p, body):
        notebook = p["notebookId"]
        version = self.version(notebook, p["diagramId"], body["diagramVersionId"])
        require(not version["redacted"], 410, "SCENE_REDACTED", "Redacted scenes cannot be exported.")
        cache = {"cacheHash": sha256(compact({"version": version["id"], "scene": version["scene"], "options": body}))}
        data = {**cache, "diagramVersionId": version["id"]}
        input_hash = sha256(compact(data))
        existing = self.store.one("SELECT j.id,j.input_hash FROM jobs j JOIN managed_artifacts a ON a.job_id=j.id "
                                  "WHERE j.notebook_id=? AND j.kind='export' AND j.input_hash IN (?,?) AND j.state='succeeded'",
                                  notebook, input_hash, sha256(compact(cache)))
        if existing:
            if existing["input_hash"] != input_hash:
                self.store.run("UPDATE jobs SET input_hash=?,input_json=? WHERE id=?",
                               input_hash, compact(data), existing["id"])
            return Reply(self.app.sources.job(existing["id"]), 202)
        content = render(version["scene"], body["format"], body.get("scale", 1), body.get("background", "white"))
        job = self.app.sources.new_job("export", notebook, data)
        identifier = new_id()
        media_type = "image/svg+xml" if body["format"] == "svg" else "image/png"
        digest, time = sha256(content), stamp()
        target = self.app.sources.managed_dir("artifacts") / identifier
        with target.open("xb") as file:
            file.write(content)
        self.store.run("INSERT INTO managed_artifacts VALUES (?,?,?,?,?,?,NULL)",
                       identifier, job, media_type, len(content), digest, time)
        self.app.sources.finish_job(job, {"kind": "artifact", "artifact": {
            "id": identifier, "mediaType": media_type, "byteSize": len(content), "sha256": digest, "createdAt": time,
        }})
        return Reply(self.app.sources.job(job), 202)
