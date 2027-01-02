"""Importing this package registers every table on Base.metadata."""
from app.models.base import Base
from app.models.conversation import TaskComment, TaskCommentRead, TaskCommentRevision
from app.models.records import (
    ActivityLog,
    Announcement,
    Notification,
    TaskApproval,
    TaskAttachment,
)
from app.models.task import Task, TaskAssignee, TaskMilestone, TaskResult
from app.models.orders import (
    PlateSend,
    OrderCall,
    OrderDesignPermission,
    OrderDesignVersion,
    OrderDesignVersionFile,
    OrderEvent,
    BankLine,
    BankStatement,
    OrderFile,
    OrderItem,
    OrderItemDesign,
    OrderPayment,
    OrderProcess,
    OrderStageTime,
    SalesOrder,
    Vendor,
)
from app.models.ad_accounts import AdClient, AdEntry, AdEntryHistory
from app.models.task_labels import TaskLabel, TaskLabelLink, TaskStar
from app.models.chat_groups import ChatGroup, ChatGroupFile, ChatGroupMember, ChatGroupMessage
from app.models.finance import FinAccount, FinCategory, FinEntry, FinParty
from app.models.product_list import DmPackage, ProductOption
from app.models.marketing import MkCampaign, MkClient, MkHandler, MkItem, MkMetric, MkPlan
from app.models.paper_stock import PaperStockMove, PaperType
from app.models.video_jobs import VideoClient, VideoJob, VideoJobEvent, VideoJobFile, VideoJobUpload
from app.models.designer_attendance import DesignerAttendance
from app.models.drive_vault import TaskDriveShare
from app.models.drive_vault import DriveFile, DriveFolder, DriveUpload, VaultAccessLog, VaultEntry, VaultShare
from app.models.estimates import Estimate, EstimateItem
from app.models.integration import AppSetting, OAuthClient, OAuthCode, OAuthToken
from app.models.billing import BillEditRequest, BillingProfile, Invoice, InvoiceItem, InvoiceVersion
from app.models.perf import PerfSample  # v2.119
from app.models.wa_leads import MetaSyncLog, WaLead, WaLeadHistory, WaLeadMessage, WaWebhookEvent  # v2.117/118
from app.models.leads import LeadAdSet, LeadQualityReport, LeadQualityRow, LeadReport, LeadReportFund, LeadReportRow
from app.models.user import Department, PushSubscription, TaskAssignTarget, User, UserSession
from app.models.recurring import TaskSeries, UserResponsibility  # v2.68
from app.models.desktop import DesktopDevice  # v2.72

__all__ = [
    "Base",
    "ActivityLog",
    "Announcement",
    "Department",
    "AppSetting",
    "BillingProfile",
    "Invoice",
    "InvoiceItem",
    "InvoiceVersion",
    "BillEditRequest",
    "LeadAdSet",
    "WaLead",
    "PerfSample",
    "WaLeadHistory",
    "MetaSyncLog",
    "WaLeadMessage",
    "WaWebhookEvent",
    "LeadQualityReport",
    "LeadQualityRow",
    "LeadReport",
    "LeadReportRow",
    "LeadReportFund",
    "Notification",
    "OAuthClient",
    "OAuthCode",
    "OAuthToken",
    "OrderCall",
    "OrderDesignPermission",
    "OrderDesignVersion",
    "OrderEvent",
    "BankLine",
    "BankStatement",
    "OrderFile",
    "OrderItem",
    "PlateSend",
    "OrderItemDesign",
    "Estimate",
    "AdClient",
    "AdEntry",
    "AdEntryHistory",
    "ChatGroup",
    "ChatGroupFile",
    "ChatGroupMember",
    "ChatGroupMessage",
    "DesignerAttendance",
    "DriveFile",
    "TaskDriveShare",
    "TaskLabel",
    "TaskLabelLink",
    "TaskStar",
    "DriveFolder",
    "DriveUpload",
    "VaultEntry",
    "VaultShare",
    "VaultAccessLog",
    "EstimateItem",
    "OrderPayment",
    "OrderProcess",
    "OrderStageTime",
    "SalesOrder",
    "Vendor",
    "PushSubscription",
    "Task",
    "TaskApproval",
    "TaskAssignTarget",
    "TaskAssignee",
    "TaskAttachment",
    "TaskComment",
    "TaskCommentRead",
    "TaskCommentRevision",
    "TaskMilestone",
    "TaskResult",
    "User",
    "UserSession",
    "VideoClient",
    "VideoJob",
    "VideoJobEvent",
    "VideoJobFile",
    "VideoJobUpload",
    "PaperStockMove",
    "PaperType",
    "OrderDesignVersionFile",
    "FinAccount",
    "FinCategory",
    "FinEntry",
    "FinParty",
    "MkCampaign",
    "MkClient",
    "MkHandler",
    "ProductOption",
    "DmPackage",
    "MkItem",
    "MkMetric",
    "MkPlan",
    "TaskSeries",
    "DesktopDevice",
    "UserResponsibility",
]
