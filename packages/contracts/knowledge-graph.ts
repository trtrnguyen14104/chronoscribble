export type GraphKind =
  'notebook' | 'topic' | 'concept' | 'unfiled' | 'source' | 'ideaGroup' | 'section';
export type GraphEdgeKind = 'hierarchy' | 'relation' | 'suggestion' | 'aggregate';
export type GraphTone = 'accepted' | 'pending' | 'inferred';
export type GraphNode = {
  id: string;
  kind: GraphKind;
  label: string;
  parentId: string | null;
  clusterId: string;
  count: number;
  depth?: number;
  draft?: boolean;
  examples?: string[];
};
export type GraphEdge = {
  id: string;
  kind: GraphEdgeKind;
  from: string;
  to: string;
  relationId?: string;
  relationType?: string;
  label?: string;
  tone?: GraphTone;
  directed?: boolean;
  count?: number;
};
export type KnowledgeGraphView = {
  graphRevision: number;
  notebookRevision: number;
  focusId: string;
  parent?: Pick<GraphNode, 'id' | 'kind' | 'label'>;
  totalNodes: number;
  scopeNodes?: number;
  sectionLabel?: string;
  totalEdges: number;
  hiddenDescendants?: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
  ideaGroups?: Record<string, string[]>;
  groupReviews?: {
    firstId: string;
    secondId: string;
    firstLabel: string;
    secondLabel: string;
    state: 'suggested' | 'accepted' | 'needs_review';
  }[];
};
