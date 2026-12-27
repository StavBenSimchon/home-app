FROM mcr.microsoft.com/playwright:v1.56.1-jammy@sha256:d518367161e599b64e4e8b83ff180be45bfe22efb78dde77fc4c2942340fe8ca

USER root
WORKDIR /home/pwuser/e2e
COPY --chown=pwuser:pwuser package.json package-lock.json ./
RUN npm ci
COPY --chown=pwuser:pwuser api-smoke.mjs playwright.config.ts ./
COPY --chown=pwuser:pwuser browser ./browser
RUN chown pwuser:pwuser /home/pwuser/e2e
USER pwuser
CMD ["npm", "run", "test:e2e"]
