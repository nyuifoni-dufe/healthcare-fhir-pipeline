from pathlib import Path
import json
from collections import Counter

# Define project and Bronze directory paths
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BRONZE_PATH = PROJECT_ROOT / "data" / "bronze"

# Discover all JSON files
json_files = sorted(BRONZE_PATH.glob("*.json"))

print("Bronze directory:", BRONZE_PATH)
print("Total JSON files:", len(json_files))

# Check whether JSON files exist
if not json_files:
    raise FileNotFoundError("No JSON files found in Bronze.")

# Select the first JSON file
sample_file = json_files[0]

print("Selected file:", sample_file.name)

# Load the JSON file
with sample_file.open("r", encoding="utf-8") as file:
    fhir_data = json.load(file)

# Explore the top-level structure
print("Python data type:", type(fhir_data))
print("Top-level keys:", list(fhir_data.keys()))
print("Resource type:", fhir_data.get("resourceType"))
print("Bundle type:", fhir_data.get("type"))

# Retrieve the bundle entries
entries = fhir_data.get("entry", [])

print("Total entries:", len(entries))

# Inspect the first entry
first_entry = entries[0]

print("\nFirst entry keys:", list(first_entry.keys()))

# Extract the resource from the first entry
first_resource = first_entry.get("resource", {})

print("First resource type:", first_resource.get("resourceType"))
print("First resource ID:", first_resource.get("id"))
print("First resource keys:", list(first_resource.keys()))

# Initialize a resource counter
resource_counts = Counter()

# Iterate through all bundle entries
for entry in entries:

    resource = entry.get("resource", {})

    resource_type = resource.get("resourceType", "Unknown")

    resource_counts[resource_type] += 1

# Display resource inventory
print("\n--- FHIR Resource Inventory ---")

for resource_type, count in resource_counts.most_common():
    print(f"{resource_type:<25} {count:>6}")

print("\nDistinct resource types:", len(resource_counts))
print("Total counted entries:", sum(resource_counts.values()))

# Verify that all bundle entries were counted
if sum(resource_counts.values()) == len(entries):
    print("Reconciliation: PASSED")
else:
    print("Reconciliation: FAILED")


print("\n--- Resource ID Exploration ---")

target_types = ["Patient", "Encounter", "Observation"]

for target_type in target_types:

    for entry in entries:

        resource = entry.get("resource", {})

        if resource.get("resourceType") == target_type:

            print(f"\nResource Type: {target_type}")
            print("Resource ID:", resource.get("id"))
            print("Full URL:", entry.get("fullUrl"))
            print("Resource Keys:", list(resource.keys()))

            break

print("\n--- Resource Reference Exploration ---")

target_types = [
    "Encounter",
    "Observation",
    "Condition",
    "Procedure",
    "Claim",
    "ExplanationOfBenefit"
]

for target_type in target_types:

    for entry in entries:

        resource = entry.get("resource", {})

        if resource.get("resourceType") == target_type:

            print(f"\nResource Type: {target_type}")
            print("Resource ID:", resource.get("id"))

            # Explore patient and encounter references
            print("Subject:", resource.get("subject"))
            print("Patient:", resource.get("patient"))
            print("Encounter:", resource.get("encounter"))
            print("Claim:", resource.get("claim"))

            break

