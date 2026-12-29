module.exports = {
  ai: {
    llm: {
      default: 'defaultModel',
      models: {
        defaultModel: {
          provider: 'openai-compatible',
          baseURL:
            process.env.LLM_BASE_URL ||
            'https://api.deepseek.com/v1',
          model: process.env.LLM_MODEL || 'deepseek-chat',
          apiKey:
            process.env.LLM_API_KEY ||
            process.env.DEEPSEEK_API_KEY ||
            process.env.OPENAI_API_KEY ||
            '',
        },
      },
    },
  },
};

