import { BlockedSenders } from '../components/BlockedSenders'
import { ProfileCard } from '../components/ProfileCard'
import { ResumeCard } from '../components/ResumeCard'
import { TrackedOrgs } from '../components/TrackedOrgs'

export function ProfileView() {
  return (
    <div className="flex flex-col gap-4 p-6">
      <h2 className="text-lg font-semibold">Profile</h2>
      <ProfileCard />
      <ResumeCard onUploaded={() => {}} />
      <TrackedOrgs onChanged={async () => {}} />
      <BlockedSenders />
    </div>
  )
}
