from models.database import labs_collection, schools_collection, students_collection, subjects_collection, orgs_collection, batches_collection

orgs_collection.delete_many({})
labs_collection.delete_many({})
schools_collection.delete_many({})
students_collection.delete_many({})
subjects_collection.delete_many({})
batches_collection.delete_many({})

orgs = [
    {"org_id": "org1", "org_name": "Organization 1"},
    {"org_id": "org2", "org_name": "Organization 2"},
]
orgs_collection.insert_many(orgs)


labs = [
    {"lab_id": "lab1", "lab_name": "Lab 1", "org_id": "org1"},
    {"lab_id": "lab2", "lab_name": "Lab 2", "org_id": "org1"},
    {"lab_id": "lab3", "lab_name": "Lab 3", "org_id": "org2"},
]
labs_collection.insert_many(labs)

schools = [
    {"school_id": "school_a", "school_name": "School A", "lab_id": "lab1", "medium": "english"},
    {"school_id": "school_b", "school_name": "School B", "lab_id": "lab1", "medium": "marathi"},
    {"school_id": "school_c", "school_name": "School C", "lab_id": "lab2", "medium": "semi-english"},
    {"school_id": "school_d", "school_name": "School D", "lab_id": "lab3", "medium": "english"},
]
schools_collection.insert_many(schools)

subjects = [
    {"subject_id": "sub1", "subject_name": "IoT", "school_id": "school_a", "academic_year": "2023-24"},
    {"subject_id": "sub2", "subject_name": "Robotics Foundation", "school_id": "school_a", "academic_year": "2023-24"},
    {"subject_id": "sub3", "subject_name": "IoT", "school_id": "school_b", "academic_year": "2023-24"},
    {"subject_id": "sub4", "subject_name": "Robotics Foundation", "school_id": "school_c", "academic_year": "2023-24"},
    {"subject_id": "sub5", "subject_name": "IoT", "school_id": "school_d", "academic_year": "2023-24"},
    {"subject_id": "sub6", "subject_name": "IoT", "school_id": "school_a", "academic_year": "2024-25"},
    {"subject_id": "sub7", "subject_name": "Robotics Foundation", "school_id": "school_b", "academic_year": "2024-25"},
]
subjects_collection.insert_many(subjects)

batches = [
    {"batch_id": "batch1", "batch_name": "Batch 1", "school_id": "school_a", "subject_id": "sub1", "academic_year": "2023-24"},
    {"batch_id": "batch2", "batch_name": "Batch 2", "school_id": "school_a", "subject_id": "sub1", "academic_year": "2023-24"},
    {"batch_id": "batch3", "batch_name": "Batch 1", "school_id": "school_a", "subject_id": "sub2", "academic_year": "2023-24"},
    {"batch_id": "batch4", "batch_name": "Batch 1", "school_id": "school_b", "subject_id": "sub3", "academic_year": "2023-24"},
    {"batch_id": "batch5", "batch_name": "Batch 1", "school_id": "school_a", "subject_id": "sub6", "academic_year": "2024-25"},
]
batches_collection.insert_many(batches)

students = [
    {"student_id": "stu1", "student_name": "Amit Sharma", "school_id": "school_a", "academic_year": "2023-24", "subject_id": "sub1", "batch_id": "batch1"},
    {"student_id": "stu2", "student_name": "Priya Patil", "school_id": "school_a", "academic_year": "2023-24", "subject_id": "sub1", "batch_id": "batch1"},
    {"student_id": "stu3", "student_name": "Rohit Desai", "school_id": "school_a", "academic_year": "2023-24", "subject_id": "sub1", "batch_id": "batch2"},
    {"student_id": "stu4", "student_name": "Sneha Kulkarni", "school_id": "school_a", "academic_year": "2023-24", "subject_id": "sub2", "batch_id": "batch3"},
    {"student_id": "stu5", "student_name": "Raj Mehta", "school_id": "school_b", "academic_year": "2023-24", "subject_id": "sub3", "batch_id": "batch4"},
    {"student_id": "stu6", "student_name": "Neha Joshi", "school_id": "school_a", "academic_year": "2024-25", "subject_id": "sub6", "batch_id": "batch5"},
    {"student_id": "stu7", "student_name": "Vikram Nair", "school_id": "school_a", "academic_year": "2024-25", "subject_id": "sub6", "batch_id": "batch5"},
]
students_collection.insert_many(students)

print("Dummy data inserted successfully!")
