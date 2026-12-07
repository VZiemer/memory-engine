"""Run the local API in a disposable process with a 60% lexical floor."""
import uvicorn

from memory_engine.adapters import postgres


def main():
    original_text = postgres.text

    def experiment(statement):
        return original_text(statement.replace(
            "ceil(cardinality(q.terms)*0.4)",
            "ceil(cardinality(q.terms)*0.6)",
        ))

    postgres.text = experiment
    uvicorn.run("memory_engine.interfaces.api:app", host="127.0.0.1", port=58050, access_log=False)


if __name__ == "__main__":
    main()
