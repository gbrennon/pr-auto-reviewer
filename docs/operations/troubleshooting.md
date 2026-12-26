# Troubleshooting

## Common Issues

### "No repos found"

**Cause:** Missing `read:user` scope on token.

**Fix:** Regenerate token with both `repo` and `read:user` scopes.

### "GitHub: 401 Unauthorized"

**Cause:** Missing or invalid GitHub token.

**Fix:** Verify `GITHUB_MANAGER_TOKEN` has `repo` scope. Generate at https://github.com/settings/tokens.

### "Self-review detected"

**Cause:** Reviewer token belongs to same account as PR author.

**Fix:** Use a different account's token for `FORGEJO_REVIEWER_TOKEN` (or `GITHUB_REVIEWER_TOKEN` for GitHub).

### "Failed to post review"

**Cause:** Invalid reviewer token or wrong username.

**Fix:**
- Verify `FORGEJO_REVIEWER_TOKEN` has `repo` scope (or `GITHUB_REVIEWER_TOKEN` for GitHub)
- Check `FORGEJO_REVIEWER_USERNAME` is correct (or `GITHUB_REVIEWER_USERNAME` for GitHub)

### "OpenAI-compatible API not available"

**Cause:** The OpenAI-compatible API server is not running or the configured host is wrong.

**Fix:**
```bash
# Check the configured OpenAI-compatible API endpoint
curl "${LLM_HOST:-http://localhost:8080}/v1/models"

# Start or restart the configured OpenAI-compatible API server if needed
```

### Service won't start

**Fix:**
```bash
# Check logs
journalctl --user -u prar.service --no-pager -f

# Verify config
cat ~/.config/prar/config
```

### Token Generation

**Codeberg:** https://codeberg.org/settings/applications

**Forgejo:** `{your-host}/user/settings/applications`

## Getting Help

Check logs for detailed error messages:
```bash
journalctl --user -u prar.service -f
# Or:
prar daemon logs
```