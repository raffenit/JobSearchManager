export type ApplicationStage =
  | 'saved'
  | 'applied'
  | 'screen'
  | 'interview'
  | 'offer'
  | 'rejected'
  | 'withdrawn'

export type JobSource = 'indeed' | 'linkedin' | 'direct' | 'other'
export type MailSource = 'gmail' | 'indeed-alert' | 'linkedin-alert' | 'other'
export type MessageDirection = 'inbound' | 'outbound'

export interface Application {
  id: number
  company: string
  role: string
  source: JobSource
  stage: ApplicationStage
  url: string | null
  location: string | null
  notes: string | null
  created_at: string
  updated_at: string
}

export interface Thread {
  id: number
  source: MailSource
  subject: string
  counterpart: string | null
  application_id: number | null
  snippet: string | null
  last_message_at: string
}

export interface Message {
  id: number
  direction: MessageDirection
  sender: string
  body_text: string | null
  sent_at: string
}
