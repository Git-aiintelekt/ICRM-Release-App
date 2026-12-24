import { IntroText, PageIntro } from '../components/PageIntro';
import { AuditTab } from './SettingsPage';

// The same audit log as Settings → Audit log, as its own page in the navigation.
function AuditLogPage() {
  return (
    <div className="page settings-page">
      <PageIntro title="Audit logs">
        <IntroText>Who signed in, what they opened, and every administrative change.</IntroText>
      </PageIntro>
      <AuditTab />
    </div>
  );
}

export default AuditLogPage;
