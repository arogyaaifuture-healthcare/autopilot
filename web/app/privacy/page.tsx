import { LEGAL } from "../legal";

export default function Privacy() {
  return (
    <div className="dash"><section className="card">
      <h1>Privacy policy (draft)</h1>
      <p>{LEGAL.business}, {LEGAL.address}, {LEGAL.email}. Last updated: {LEGAL.updated}.</p>
      <h2>What we collect</h2>
      <p>Your name and email. When you connect YouTube or Instagram: channel details, your videos or posts and their statistics, audience analytics, and access tokens (stored encrypted). Scripts and videos we make for you. If you use the inbox assistant: your mail server login (stored encrypted), and sender, subject and the replies we write; when a reply waits for your approval, also a short excerpt of the message. If you turn on comment management: the new comments on your videos (commenter&apos;s display name and text), our drafts and what was done with them. If you turn on new-upload management: the title, description and tags before and after, and the channel report.</p>
      <h2>How we use it</h2>
      <p>To analyse your channel, make and publish your videos, draft email and comment replies, post or hold comments when you have allowed it, and bill credits. Text needed for these tasks is sent to our AI, voice, footage, payment and email providers: {LEGAL.providers}.</p>
      <h2>Google and YouTube data</h2>
      <p>This app uses YouTube API Services. By using it you also agree to the <a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a>. See the <a href="https://policies.google.com/privacy">Google Privacy Policy</a>. Our use of information received from Google APIs follows the Google API Services User Data Policy, including the Limited Use requirements. You can remove our access at <a href="https://myaccount.google.com/permissions">your Google account permissions</a>.</p>
      <h2>Deleting your data</h2>
      <p>Account &gt; Delete account removes your account, videos, scripts, connections, stored comments and email records. A one-way fingerprint of your email address is kept so welcome credits are not given twice. {LEGAL.backups} Video files are deleted automatically after a limited period shown in the app.</p>
    </section></div>
  );
}
