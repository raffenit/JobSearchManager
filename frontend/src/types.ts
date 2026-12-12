export type ApplicationStage =
  | 'saved'
  | 'applied'
  | 'active'
  | 'screen'
  | 'interview'
  | 'offer'
  | 'rejected'
  | 'withdrawn'

export type JobSource = 'indeed' | 'linkedin' | 'direct' | 'other'
export type ApplicationKind = 'job' | 'staffing'
export type MailSource = 'gmail' | 'indeed-alert' | 'linkedin-alert' | 'ats' | 'other'
export type MessageDirection = 'inbound' | 'outbound'

export type MatchVerdict = 'matched' | 'partial' | 'missing'

export interface MatchRequirement {
  text: string
  kind: string
  category: string
  verdict: MatchVerdict
  evidence: string
}

export interface ResumeItem {
  text: string
  verdict: 'used' | 'partial' | 'unused'
}

export interface MatchAnalysis {
  status: 'running' | 'done' | 'error'
  started_at?: string
  analyzed_at?: string
  error?: string
  requirements?: MatchRequirement[]
  resume_items?: ResumeItem[]
  summary?: string
  description_source?: string
}

export interface Application {
  id: number
  company: string
  role: string
  source: JobSource
  stage: ApplicationStage
  kind: ApplicationKind
  url: string | null
  location: string | null
  notes: string | null
  match_analysis: MatchAnalysis | null
  created_at: string
  updated_at: string
}

export type JunkReason = 'sender' | 'topic' | 'personal' | 'other'

export type MailKind = 'outreach' | 'update' | 'research'

export type RiskFlag =
  | 'payment_requested'
  | 'sensitive_info_requested'
  | 'urgency_pressure'
  | 'free_email_sender'

export interface Thread {
  id: number
  source: MailSource
  mail_kind: MailKind
  risk_flags: RiskFlag[] | null
  subject: string
  counterpart: string | null
  application_id: number | null
  snippet: string | null
  last_message_at: string
  match_score: number
  needs_review: boolean
  review_verdict: 'relevant' | 'junk' | null
  junk_reason: JunkReason | null
  provider_thread_id: string | null
}

export interface BlockedSender {
  id: number
  pattern: string
  kind: 'domain' | 'email'
  created_at: string
}

export interface Message {
  id: number
  direction: MessageDirection
  sender: string
  body_text: string | null
  sent_at: string
}

export interface TrackedOrg {
  id: number
  name: string
  domain: string
  domain_aliases: string | null
  careers_url: string | null
  is_staffing: boolean
  created_at: string
}

export type ListingStatus = 'new' | 'saved' | 'dismissed' | 'applied' | 'filtered'

export interface UserProfile {
  id: number
  email: string
  target_locations: string | null
  role_domains: string | null
  excluded_keywords: string | null
  company_size_pref: string | null
  employment_types: string | null
  notes: string | null
  full_name: string | null
  phone: string | null
  linkedin_url: string | null
  portfolio_url: string | null
  salary_expectation: string | null
  work_authorization: string | null
  resume_filename: string | null
  resume_uploaded_at: string | null
  updated_at: string
}

export interface ResumeInfo {
  filename: string | null
  uploaded_at: string | null
  text: string | null
}

export interface LLMProviderSetting {
  name: string
  base_url: string
  model: string
  /** Embeddings model override; empty = provider default. */
  embedding_model: string
  /** Opt-in: native batch embeddings endpoint (Gemini paid tiers). */
  embedding_batch: boolean
  /** Masked display value; submit it back unchanged to keep the stored key. */
  api_key: string
  key_set: boolean
}

export interface LLMSettings {
  source: 'custom' | 'env'
  providers: LLMProviderSetting[]
}

export interface JobListing {
  id: number
  source: string
  external_id: string | null
  title: string
  company: string
  url: string
  location: string | null
  description: string | null
  match_score: number | null
  salary_min: number | null
  salary_max: number | null
  salary_text: string | null
  seniority: string | null
  status: ListingStatus
  tracked_org_id: number | null
  first_seen_at: string
  last_seen_at: string
}
