export function TestingPermissionNotice() {
  return (
    <div className="notice warning small" role="note">
      <strong>Get written permission before testing a commercial filter.</strong> Do not deliver test mail to Gmail or Google Workspace yet. Google's{" "}
      <a href="https://workspace.google.com/terms/use_policy.html" target="_blank" rel="noreferrer">
        acceptable-use policy
      </a>{" "}
      restricts testing its filters unless your agreement allows it, and its{" "}
      <a href="https://support.google.com/a/answer/81126" target="_blank" rel="noreferrer">
        sender guidelines
      </a>{" "}
      advise against sending test phishing. The customer's consent may not be enough. For Microsoft 365, check the{" "}
      <a href="https://www.microsoft.com/en-us/msrc/pentest-rules-of-engagement" target="_blank" rel="noreferrer">
        testing rules
      </a>{" "}
      and ask first. DNS verification and a second admin's approval do not replace the provider's permission.
    </div>
  );
}
