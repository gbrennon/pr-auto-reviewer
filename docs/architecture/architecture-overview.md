# Overview

The entry point is the Python CLI (`uv run python -m pr_auto_reviewer`).
All operations — bootstrap, PR watching, daemon management, command
processing — are handled by the Python application. Run `prar --help`
for available commands.

## Architecture

The project follows **Hexagonal Architecture (Ports and Adapters)** with four
layers:

```
┌─────────────────────────────────────────────────────────────────┐
│                    PRESENTATION LAYER                           │
│  command_line_interface.py (argparse)                                              │
│  └─ CliRunner (subcommand dispatch)                             │
│  └─ CompositionRoot (bootstrap, DI wiring)                      │
│  └─ PollingDaemon (watch-prs loop)                              │
└────────────────────────────┬────────────────────────────────────┘
                             │ calls ──── Driving Ports (Inbound)
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                    APPLICATION LAYER                            │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Use Case Implementations                              │    │
│  │   ReviewPullRequestService                              │    │
│  │   ProcessIssueCommandsService                           │    │
│  │   MultiPhaseReviewOrchestrator                          │    │
│  │   AgentConversationService                              │    │
│  │   FindingVerifier                                       │    │
│  │   FindingAggregator                                     │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Inbound Ports (Protocols)                             │    │
│  │   ReviewPullRequestUseCase                              │    │
│  │   ProcessIssueCommandsUseCase                           │    │
│  │   RunMultiPhaseReviewUseCase                            │    │
│  │   RunAgentConversationUseCase                           │    │
│  │   VerifyFindingsUseCase                                 │    │
│  │   AggregateReviewFindingsUseCase                        │    │
│  │   ParseReviewTurnUseCase                                │    │
│  │   RegisterIssuePort                                     │    │
│  │   AuditRemediationPort                                │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Domain Services                                       │    │
│  │   ReviewFindingParser                                      │    │
│  │   IssueCommandParser                                    │    │
│  │   ReviewFindingFactory                                     │    │
│  │   LoggerPort (domain-owned diagnostic port)          │    │
│  └─────────────────────────────────────────────────────────┘    │
└────────────────────────────┬────────────────────────────────────┘
                             │ calls ──── Driven Ports (Outbound)
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                    INFRASTRUCTURE LAYER                         │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   OUTBOUND PORTS (Interfaces)                           │    │
│  │   ChangesetFetcherPort                                  │    │
│  │   ReviewContextFactoryPort                              │    │
│  │   LlmReviewPort                                         │    │
│  │   ReviewPublisherPort                                   │    │
│  │   PullRequestRepository                                 │    │
│  │   RepositoryContextPort                                 │    │
│  │   FragmentRepositoryPort                                │    │
│  │   PromptRendererPort                                    │    │
│  │   ComposeReviewPromptPort                               │    │
│  │   CommentReaderPort                                     │    │
│  │   CommentPublisherPort                                  │    │
│  │   IssueTrackerPort                                      │    │
│  │   CommandBusPort                                        │    │
│  │   ReviewReaderPort                                      │    │
│  │   TokenVerifierPort                                     │    │
│  │   CloneUrlResolverPort                                  │    │
│  │   LocalRepositoryPort                                   │    │
│  │   AgentChatPort                                         │    │
│  │   ToolExecutionPort                                     │    │
│  │   NotifierPort                                          │    │
│  │   ResponseParserPort                                    │    │
│  │   ConversationLoggerPort                                │    │
│  │   ReasonBuilderPort                                     │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   ADAPTERS (Implementations)                            │    │
│  │   GitPlatformHttpClient (GitHub/Forgejo)                │    │
│  │   LocalChangesetFetcher (local git clone)               │    │
│  │   LocalRepositoryContext                                │    │
│  │   Github/Forgejo ReviewPublisher                        │    │
│  │   Github/Forgejo ReviewReader                           │    │
│  │   Github/Forgejo CommentReader/Publisher                │    │
│  │   Github/Forgejo IssueTracker                          │    │
│  │   Github/Forgejo PrLister/RepoLister                    │    │
│  │   Composite* adapters (multi-platform)                  │    │
│  │   TerminalReviewPublisherAdapter                        │    │
│  │   NullPullRequestRepository / JsonFilePullRequestRepo   │    │
│  │   OpenAI-compatibleLlmAdapter / OpenAI-compatibleExploratoryChatAdapter       │    │
│  │   OpenAI-compatibleAgentAdapter / OpenAI-compatibleChatClient                 │    │
│  │   FileSystemFragmentRepository                          │    │
│  │   Jinja2Renderer                                        │    │
│  │   ComposeReviewPromptAdapter                            │    │
│  │   InMemoryCommandBus                                    │    │
│  │   PreflightVerifier                                     │    │
│  │   RateLimitTracker / RateLimitStore / RateLimitWaiter   │    │
│  │   Https/SshCloneUrlResolver                             │    │
│  │   LinuxNotifier                                         │    │
│  │   TokenResolver / OrgTokenOverrides / RoleSuffixParser  │    │
│  │   RepoUpdateTracker / HttpRequestCounter                │    │
│  │   ConversationLogger                                    │    │
│  │   PythonLoggerAdapter / EventLoggerAdapter            │    │
│  │   TempFileCleaner                                       │    │
│  └─────────────────────────────────────────────────────────┘    │
└────────────────────────────┬────────────────────────────────────┘
                             │ implements
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                      DOMAIN LAYER                               │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Entities (Aggregate Roots)                            │    │
│  │   PullRequest                                           │    │
│  │   Issue                                                 │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Value Objects (frozen=True)                           │    │
│  │   CodeReview, ReviewVerdict, ReviewFinding                 │    │
│  │   ReviewSuggestion, ReviewPraise                        │    │
│  │   ItemSeverity, IssueCategory                           │    │
│  │   PullRequestId, CommitSha, PullRequestDiff             │    │
│  │   RepositoryContext, CommentId, TokenSlug               │    │
│  │   IssueCommand, PrComment                               │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Domain Events & Commands (CQRS)                       │    │
│  │   ReviewPullRequestCommand                              │    │
│  │   ProcessIssueCommandsCommand                           │    │
│  │   RunMultiPhaseReviewCommand                            │    │
│  │   RunAgentConversationCommand                           │    │
│  │   VerifyFindingsCommand                                 │    │
│  │   AggregateReviewFindingsCommand                        │    │
│  │   ParseReviewTurnCommand                                │    │
│  │   RegisterIssueCommand                                  │    │
│  │   PhaseCompletedEvent, FindingsAggregatedEvent         │    │
│  │   ConversationCompletedEvent, ReviewTurnParsedEvent    │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Domain Errors                                         │    │
│  │   LlmUnavailableError, ReviewPublishError               │    │
│  │   PullRequestNotFoundError, EmptyDiffError              │    │
│  │   PreflightVerificationError, DomainError               │    │
│  │   Invalid*Error, IssueCreationError                     │    │
│  │   LLMResponseMalformedError, RepositoryCorruptedError   │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Agent System                                          │    │
│  │   AdvisorAgent, ArchitectAgent, EngineerAgent,         │    │
│  │   ManagerAgent                                          │    │
│  │   Conversation, ConversationMessage, PhaseResult        │    │
│  │   TurnParseResult, ReviewPhase                          │    │
│  └─────────────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │   Fragment Domain                                       │    │
│  │   ComposedPrompt, PromptFragment, ReviewContext         │    │
│  └─────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
```

`LoggerPort` is owned by Domain and implemented in infrastructure.
