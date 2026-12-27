"""Lets DeepEval's AI-judged metrics use any model this project supports."""

from deepeval.models import DeepEvalBaseLLM

from job_hunt_agent.llm import load_model


class Judge(DeepEvalBaseLLM):
    def __init__(self, choice: str):
        self.choice = choice
        super().__init__(choice)

    def load_model(self):
        return load_model(self.choice)

    def generate(self, prompt: str, schema=None):
        if schema is None:
            return self.model.invoke(prompt).text
        return self.model.with_structured_output(schema, method="json_schema").invoke(prompt)

    async def a_generate(self, prompt: str, schema=None):
        return self.generate(prompt, schema)

    def get_model_name(self) -> str:
        return self.choice
