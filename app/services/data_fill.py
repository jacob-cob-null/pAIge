from faker import Faker
from app.services.template import ReportLabLayout

fake = Faker()

def layout_data(layout: ReportLabLayout, manifest=None) -> ReportLabLayout:
    """
    Populates layout placeholders with mock data using Faker.
    """
    for el in layout.elements:
        ph = el.placeholder.lower()
        if "name" in ph:
            el.value = fake.name()
        elif "date" in ph:
            el.value = fake.date()
        elif "address" in ph or "location" in ph:
            el.value = fake.address().replace('\n', ', ')
        elif "amount" in ph or "price" in ph or "total" in ph or "currency" in ph:
            el.value = f"${fake.pyfloat(left_digits=3, right_digits=2, positive=True)}"
        elif "number" in ph or "id" in ph:
            el.value = str(fake.random_number(digits=6))
        elif "company" in ph:
            el.value = fake.company()
        elif "phone" in ph:
            el.value = fake.phone_number()
        elif "email" in ph:
            el.value = fake.email()
        elif "text" in ph or "desc" in ph:
            el.value = fake.sentence()
        else:
            el.value = fake.word()
            
    return layout
