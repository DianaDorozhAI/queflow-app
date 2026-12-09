"""ORM models. Import all here so Alembic autogenerate sees every table."""

from app.models.agent import (
    AgentActivity,
    AgentSession,
    ApiKey,
    MemberChannel,
    PersonalAccessToken,
    Webhook,
)
from app.models.ai import AiAttempt, AiLaunchTemplate, ManagedAgent, ModelConnection
from app.models.base import Base
from app.models.context_document import ContextDocument
from app.models.core import (
    Member,
    Product,
    ProductArea,
    TaskType,
    Workspace,
)
from app.models.crm import DEAL_STAGES, Company, Contact, Deal
from app.models.github import GitHubConnection, GitHubIdentity, TaskGitHubBranch
from app.models.project_rule import ProjectRule, TaskRuleLink
from app.models.sprint import SPRINT_STATES, Sprint
from app.models.task import Attachment, Comment, Task
from app.models.task_event import TaskEvent

__all__ = [
    "Base",
    "ContextDocument",
    "AiAttempt",
    "AiLaunchTemplate",
    "ManagedAgent",
    "ModelConnection",
    "ProjectRule",
    "TaskRuleLink",
    "GitHubConnection",
    "GitHubIdentity",
    "TaskGitHubBranch",
    "Workspace",
    "Member",
    "Product",
    "ProductArea",
    "TaskType",
    "Task",
    "Comment",
    "Attachment",
    "TaskEvent",
    "AgentSession",
    "AgentActivity",
    "ApiKey",
    "MemberChannel",
    "PersonalAccessToken",
    "Webhook",
    "Company",
    "Contact",
    "Deal",
    "DEAL_STAGES",
    "Sprint",
    "SPRINT_STATES",
]
