import type { Metadata } from "next";
import LegalPage, { CONTACT } from "@/components/LegalPage";

export const metadata: Metadata = { title: "Terms of Service | FrameDrop", description: "Terms of Service for the FrameDrop hackathon demo.", alternates: { canonical: "/terms" } };

export default function Terms() {
  return (
    <LegalPage label="Legal" title="Terms of Service" updated="13 December 2026">
      <section>
        <h2>What FrameDrop is</h2>
        <p>FrameDrop is a hackathon demo built for Hackstage 2026. It analyses public livestream and video content, finds the peak moments, and generates short vertical (9:16) clips with hooks and a plain-language explanation of why each moment was chosen. It is an experimental project, provided as is, without warranty or any uptime guarantee.</p>
      </section>
      <section>
        <h2>Using the site</h2>
        <ul>
          <li>You may browse clips, view the analysis, and download clips for personal, non-commercial use.</li>
          <li>The source videos, chat and comments belong to their original creators and platforms. You are responsible for respecting their rights before you republish anything.</li>
          <li>Do not attempt to disrupt the service, probe it for vulnerabilities, or use it to process content you have no right to use.</li>
        </ul>
      </section>
      <section>
        <h2>TikTok drafts</h2>
        <p>An authorized creator can connect their own TikTok account and send FrameDrop clips to their own TikTok drafts through TikTok&apos;s official Content Posting API. FrameDrop uploads to drafts only, and only when the creator triggers it or turns on automatic drafting. FrameDrop never publishes publicly on a creator&apos;s behalf. Anything posted afterwards is the creator&apos;s own action and responsibility, and TikTok&apos;s own terms apply to it.</p>
      </section>
      <section>
        <h2>Changes and termination</h2>
        <p>We may change, suspend or remove the demo at any time. Access to the TikTok integration can be revoked by the creator at any time in TikTok settings, or by contacting us.</p>
      </section>
      <section>
        <h2>Liability</h2>
        <p>To the extent permitted by law, the FrameDrop team is not liable for any loss arising from the use of this demo. Clips are generated automatically and may contain transcription or detection errors.</p>
      </section>
      <section>
        <h2>Contact</h2>
        <p>Questions: <a href={`mailto:${CONTACT}`}>{CONTACT}</a>. See also the <a href="/privacy">Privacy Policy</a>.</p>
      </section>
    </LegalPage>
  );
}
