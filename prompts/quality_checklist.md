# Code Quality Checklist

Use this checklist when reviewing code. Not all items apply to every change.

## Architecture & Design
- [ ] Changes follow existing patterns in the codebase
- [ ] New dependencies are justified and minimal
- [ ] No circular dependencies introduced
- [ ] Proper separation of concerns

## Code Quality
- [ ] Code is readable and self-documenting
- [ ] Complex logic has explanatory comments
- [ ] No dead code or commented-out code
- [ ] DRY principle followed (no copy-paste)
- [ ] Functions/methods have single responsibility
- [ ] Appropriate error messages for debugging

## Security
- [ ] No hardcoded credentials or secrets
- [ ] Input validation on all user inputs
- [ ] SQL queries use parameterization
- [ ] Proper authentication/authorization checks
- [ ] Sensitive data is not logged

## Performance
- [ ] No obvious N+1 queries
- [ ] Large collections handled efficiently
- [ ] Caching considered where appropriate
- [ ] No unnecessary database calls
- [ ] Async/await used properly

## Error Handling
- [ ] Exceptions are caught at appropriate levels
- [ ] Errors are logged with context
- [ ] User-friendly error messages
- [ ] Resources cleaned up in finally/using blocks

## Testing
- [ ] New code has tests
- [ ] Tests cover edge cases
- [ ] Test names are descriptive
- [ ] Mocks/stubs used appropriately

## Documentation
- [ ] Public APIs documented
- [ ] Breaking changes documented
- [ ] README updated if needed
- [ ] Complex algorithms explained
