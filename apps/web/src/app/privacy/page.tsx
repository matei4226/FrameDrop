import type { Metadata } from "next";
import LegalPage, { CONTACT } from "@/components/LegalPage";

export const metadata: Metadata = { title: "Privacy Policy | FrameDrop", description: "Privacy Policy for the FrameDrop hackathon demo.", alternates: { canonical: "/privacy" } };

export default function Privacy() {
  return (
    <LegalPage label="Legal" title="Privacy Policy" updated="13 December 2026">
      <section>
        <h2>Summary</h2>
        <p>FrameDrop is a hackathon demo (Hackstage 2026). It collects as little as possible. There are no ads, no trackers, and we do not sell or share personal data.</p>
      </section>
      <section>
        <h2>Content we process</h2>
        <p>FrameDrop analyses publicly available livestream and video content (audio, transcript, public chat and comments, and video frames) to find peak moments and cut short clips. This content comes from public sources and is used only to generate clips and their analysis. Chat authors and comment text shown in the analysis come from those public sources.</p>
      </section>
      <section>
        <h2>Visitors</h2>
        <p>Browsing the site does not require an account. The server keeps ordinary operational logs. Download counts and demo engagement numbers are stored as anonymous counters. If you use the admin mode, the token is kept only in your browser tab&apos;s session storage and is cleared when the tab closes.</p>
      </section>
      <section>
        <h2>TikTok connection</h2>
        <ul>
          <li>We store TikTok OAuth tokens only for the creator account that was connected.</li>
          <li>We use them only to upload clips to that creator&apos;s drafts, when the creator triggers it or enables automatic drafting, through TikTok&apos;s official Content Posting API.</li>
          <li>We never post publicly on a creator&apos;s behalf, and we do not read their private content.</li>
          <li>Access can be revoked at any time in TikTok settings (Security, Manage app permissions). After revocation the stored tokens stop working, and we will delete them on request.</li>
        </ul>
      </section>
      <section>
        <h2>Retention and deletion</h2>
        <p>Generated clips and analysis are kept while the demo runs. To have stored tokens or other data removed, email <a href={`mailto:${CONTACT}`}>{CONTACT}</a>.</p>
      </section>
      <section>
        <h2>Contact</h2>
        <p><a href={`mailto:${CONTACT}`}>{CONTACT}</a>. See also the <a href="/terms">Terms of Service</a>.</p>
      </section>
    </LegalPage>
  );
}
