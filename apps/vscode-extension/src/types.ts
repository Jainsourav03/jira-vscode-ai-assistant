export type TicketComment = {
    author?: string;
    body: string;
};

export type Ticket = {
    key: string;
    title: string;
    description?: string;
    status?: string;
    priority?: string;
    url?: string;
    assigneeEmail?: string;
    projectKey?: string;
    receivedAt?: string;
    assigneeDisplayName?: string;  
    comments?: Array<{
        author?: string;
        body: string;
    }>;
};

export type TicketAssignedEvent = {
    event_type: 'ticket_assigned';
    ticket_key: string;
    ticket_title: string;
    ticket_description?: string;
    ticket_status?: string;
    ticket_priority?: string;
    ticket_url?: string;
    assignee_email?: string;
    comments?: string[];
};

export type TicketMetadata = {
    projectKey?: string;
    assigneeDisplayName?: string;
};

export type DeveloperContextSubmission = {
    userEmail: string;
    additionalContext: string;
    repoPath?: string;
    activeFile?: string;
    branchName?: string;
    notes?: string;
};

export type SubmitContextMessage = {
    type: 'submit_context';
    ticketKey: string;
    additionalContext: string;
};

export type RunAiMessage = {
    type: 'run_ai';
    ticketKey: string;
    prompt?: string;
    additionalContext?: string;
};

export type FetchJiraMessage = {
    type: 'fetch_jira';
    ticketKey: string;
};

export type WebviewReadyMessage = {
    type: 'webviewReady';
};

export type ConnectionStatus =
    | 'connected'
    | 'connecting'
    | 'disconnected'
    | 'error';

export type StructuredTicketSummary = {
    ticket_key: string;
    status: string;
    priority: string;
    description_summary: string;
    root_cause: string;
    action_items: string[];
    code_guidance?: string;
    testing_strategy?: string[];
};

export type AiAnalysisResult = {
    success: boolean;
    ticketKey: string;
    structured?: StructuredTicketSummary;
    analysis: string;
    provider: string;
    model: string;
    createdAt?: string;
};