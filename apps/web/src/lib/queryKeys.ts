// Centralized TanStack Query key factory
export const qk = {
  me: () => ["me"] as const,
  products: () => ["products"] as const,
  product: (id: string) => ["products", id] as const,
  statuses: (productId: string) => ["products", productId, "statuses"] as const,
  taskTypes: (productId: string) => ["products", productId, "task-types"] as const,
  areas: (productId: string) => ["products", productId, "areas"] as const,
  tasks: (productId: string) => ["tasks", productId] as const,
  /** Children of a process (parent task) — GET /tasks?parent_id=… */
  processChildren: (parentId: string) => ["tasks", "process-children", parentId] as const,
  members: () => ["members"] as const,
  // Sprints — the time frame the roadmap and the board filter by.
  sprints: (productId: string) => ["sprints", productId] as const,
  sprintBurndown: (sprintId: string) => ["sprints", sprintId, "burndown"] as const,
  // Phase 2A — agents
  agents: () => ["agents"] as const,
  aiSetup: () => ["ai-setup"] as const,
  aiTemplates: () => ["ai-templates"] as const,
  aiWorkflow: (taskId: string) => ["ai-workflow", taskId] as const,
  githubConnection: (memberId?: string) => ["github-connection", memberId] as const,
  githubBranches: (taskId: string) => ["github-branches", taskId] as const,
  githubProjectRepositories: (productId: string) => ["github-project-repositories", productId] as const,
  projectRules: (productId: string) => ["project-rules", productId] as const,
  contextAttachments: (productId: string) => ["context-attachments", productId] as const,
  contextDocuments: (productId: string) => ["context-documents", productId] as const,
  taskAttachments: (taskId: string) => ["task-attachments", taskId] as const,
  taskLinkedRules: (taskId: string) => ["task-linked-rules", taskId] as const,
  agentKeys: (agentId: string) => ["agents", agentId, "keys"] as const,
  taskDetail: (taskId: string) => ["task-detail", taskId] as const,
  taskComments: (taskId: string) => ["task-comments", taskId] as const,
  // Phase 4 — CRM
  companies: () => ["companies"] as const,
  contacts: () => ["contacts"] as const,
  deals: () => ["deals"] as const,
  deal: (dealId: string) => ["deal", dealId] as const,
  dealStages: () => ["deal-stages"] as const,
  companyTasks: (companyId: string) => ["tasks", "company", companyId] as const,
  companySprints: (companyId: string) => ["sprints", "company", companyId] as const,
  dealTasks: (dealId: string) => ["deal-tasks", dealId] as const,
  // Activity Journal (audit log)
  events: (limit: number, offset: number) => ["events", limit, offset] as const,
  taskEvents: (taskId: string) => ["task-events", taskId] as const,
};
