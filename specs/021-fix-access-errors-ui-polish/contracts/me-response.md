# Contract delta: `GET /api/me` (and the `POST /api/auth/dev-login` response)

**Change**: version 1 → 2, additive; owner agent-00; consumer `web`.

```yaml
MeResponse:
  type: object
  required: [user_id, roles, granted_roles, mfa_auth_time, csrf_token, name, email]
  properties:
    user_id:       {type: string}            # still returned for API calls; never displayed
    name:          {type: string, maxLength: 120}   # "" when unknown
    email:         {type: string, maxLength: 254}   # "" when unknown
    roles:         {type: array, items: {enum: [viewer, buyer, approver, admin]}}   # effective roles (drives the UI)
    granted_roles: {type: array, items: {enum: [viewer, buyer, approver, admin]}}   # what the user holds (shown in the header)
    mfa_auth_time: {type: string, format: date-time}
    csrf_token:    {type: string}
```

The header shows `name`, else `email`, else "Usuario", followed by the Spanish labels of `granted_roles` (`role.viewer`, `role.buyer`, `role.approver`, `role.admin` in `es-ES.json`).
