from liteparse import LiteParse, models

def main():
    print("Checking OCRia-nano...")

    models.pull("ocria-nano")

    parser = LiteParse(
        ocr_backend="ocria-nano",
        output_format="markdown"
    )

    result = parser.parse("samples/test_invoice.pdf")

    print("\nExtracted document:")
    print(result.text)


if __name__ == "__main__":
    main()