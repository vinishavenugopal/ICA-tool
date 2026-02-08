# Default Basespace to ICA data link setup
import json


def configure_projects(project_cfg, update_defaults = True):
    """
    Populate the config_bssh_to_ica.yaml file with the selected Basespace and ICA project IDs and parent folders.
    These will be the default projects used for linking data from Basespace to ICA then running DRAGEN and uploading to Emedgene.
    The projects must already exist.
    These will also include the parent directory within which new FQs 
    
    # config_bssh_to_ica.yaml

        config_bssh_to_ica:
        backend             : bssh_ica

        # Basespace
        bssh_project_id     : POPULATED_LATER
        bssh_project_name   : POPULATED_LATER
        bssh_parent_dir_id  : POPULATED_LATER
        bssh_parent_dir_name    : POPULATED_LATER

        # ICA
        project_id          : POPULATED_LATER # ICA project ID, matches config_run_ica.yaml
        project_name        : POPULATED_LATER # ICA project name, matches config_run_ica.yaml
        parent_dir_id       : POPULATED_LATER
        parent_dir_name     : POPULATED_LATER

    """
    import json, sys, pprint
    from utils.utils import load_config, save_config
    from utils.ica import ica, ica_norm

    cfg = load_config(project_cfg)
    # pprint.pprint(cfg)
    try:
        
        # Get projects
        projects_out = ica(["projects", "list", "--max-items", "10", "--output-format", "json"])
        projects = json.loads(projects_out).get("items", [])
        if not projects:
            print("No ICA projects found for this account. Revisit your project context and ICA CLI configuration, which must contain valid entries for server-url and x-api-key. access-token can be empty, colormode can be 'none' and output-format should be left as default, 'table'. Exiting.")
            sys.exit(1)

        # Basespace Project Selection
        print("\nAvailable Projects:")
        for i, proj in enumerate(projects[:15]):
            name = proj.get("name")
            proj_id = proj.get("id")
            print(f"  {i+1}. {name} ({proj_id})")
    
        while True:
            try:
                visible = projects[:15]
                choice = input(f"\nSelect project (likely Basespace) with sequencing and QC data (1-{len(visible)}): ").strip()
                idx = int(choice) - 1
                if 0 <= idx < len(visible):
                    selected_project = visible[idx]
                    cfg["config_bssh_to_ica"]["bssh_project_id"] = selected_project["id"]
                    cfg["config_bssh_to_ica"]["bssh_project_name"] = selected_project["name"]
                    print(f"Selected Project: {selected_project.get('name')} ({selected_project['id']})")
                    break
                else:
                    print("Invalid input. Please enter a valid number.")
                    continue
            except (ValueError, KeyError):
                print("Invalid input. Please enter a valid number.")

        # Basespace FQ Parent Directory (ex. / or /ilmn-analyses/)
        bssh_project_id = cfg["config_bssh_to_ica"]["bssh_project_id"]
        bssh_project_name = cfg["config_bssh_to_ica"]["bssh_project_name"] 
        sortby = "timeModified Desc"
        folders_out = ica([
            "projectdata", "list",
            "--data-type", "FOLDER", 
            "--parent-folder", "/",
            "--max-items", "50",
            "--sort-by", sortby,
            "--project-id", bssh_project_id,
            "--output-format", "json",
        ])

        folders = json.loads(folders_out).get("items", [])
        if not folders:
            print("No folders found for this project. Revisit your project context and ICA CLI configuration, which must contain valid entries for server-url and x-api-key. access-token can be empty, colormode can be 'none' and output-format should be left as default, 'table'. Exiting.")
            sys.exit(1)

        print(f"\nAvailable Folders in {bssh_project_name}:")
        for i, folder in enumerate(folders[:15]):  
            name = folder.get("details").get("name")
            folder_id = folder.get("id")
            # owningProjectName = folder.get("details").get("owningProjectName")
            appname = folder.get("details").get("application").get("name")
            print(f"  {i+1}. Mgmt:{appname}. {name} ({folder_id})")
        while True:
            try:
                visible = folders[:15]
                choice = input(f"\nSelect directory where new data appear over time  (1-{len(visible)}). Input 0 to set as '/': ").strip()
                idx = int(choice) - 1
                if idx == -1:
                    cfg["config_bssh_to_ica"]["bssh_parent_dir_id"] = "root_so_no_id"
                    cfg["config_bssh_to_ica"]["bssh_parent_dir_name"] = "/"
                    break
                elif 0 <= idx < len(visible):
                    #print("This is ok")
                    selected_folder = visible[idx]
                    #pprint.pprint(selected_folder)
                    cfg["config_bssh_to_ica"]["bssh_parent_dir_id"] = selected_folder["id"]
                    cfg["config_bssh_to_ica"]["bssh_parent_dir_name"] = ica_norm(selected_folder.get("details").get("name"))
                    print(f"Selected Parent Directory: {selected_folder.get('details').get('name')} {selected_folder['id']}")
                    break
                else:
                    print("Invalid input. Please enter a valid number.")
                    continue
            except (ValueError, KeyError):
                print("Invalid input. Please enter a valid number.")        


        # ICA Project Selection    
        print("\nAvailable Projects:")
        for i, proj in enumerate(projects[:15]):
            name = proj.get("name")
            proj_id = proj.get("id")
            print(f"  {i+1}. {name} ({proj_id})")   
        while True:
            try:
                visible = projects[:15]
                choice = input(f"\nSelect ICA project from which to launch DRAGEN and store results (1-{len(visible)}): ").strip()
                idx = int(choice) - 1
                if 0 <= idx < len(visible):
                    selected_project = visible[idx]
                    cfg["config_bssh_to_ica"]["project_id"] = selected_project["id"]
                    cfg["config_bssh_to_ica"]["project_name"] = selected_project["name"]
                    print(f"Selected Project: {selected_project.get('name')} ({selected_project['id']})")

                    break
                else:
                    print("Invalid input. Please enter a valid number.")
                    continue
            except (ValueError, KeyError):
                print("Invalid input. Please enter a valid number.")

        # ICA Analysis Parent Directory (ex. / or /DRAGEN_Germline_Whole_Genome/)
        project_id = cfg["config_bssh_to_ica"]["project_id"]
        project_name = cfg["config_bssh_to_ica"]["project_name"] 
        sortby = "timeModified Desc"
        folders_out = ica([
            "projectdata", "list",
            "--data-type", "FOLDER", 
            "--parent-folder", "/",
            "--max-items", "50",
            "--sort-by", sortby,
            "--project-id", project_id,
            "--output-format", "json",
        ])
        folders = json.loads(folders_out).get("items", [])
        if not folders:
            print("No folders found for this project. Revisit your project context and ICA CLI configuration, which must contain valid entries for server-url and x-api-key. access-token can be empty, colormode can be 'none' and output-format should be left as default, 'table'. Exiting.")
            sys.exit(1)

        print(f"\nAvailable Folders in {project_name}:")
        for i, folder in enumerate(folders[:15]):
            name = folder.get("details").get("name")
            folder_id = folder.get("id")
            # owningProjectName = folder.get("details").get("owningProjectName")
            appname = folder.get("details").get("application").get("name")
            print(f"  {i+1}. Mgmt:{appname}. {name} ({folder_id})")
        while True:
            try:
                visible = folders[:15]
                choice = input(f"\nSelect ICA directory where DRAGEN outputs will go (1-{len(visible)}): ").strip()
                idx = int(choice) - 1
                if 0 <= idx < len(visible):
                    selected_folder = visible[idx]
                    cfg["config_bssh_to_ica"]["parent_dir_id"] = selected_folder["id"]
                    cfg["config_bssh_to_ica"]["parent_dir_name"] = ica_norm(selected_folder.get("details").get("name"))
                    print(f"Selected ICA Parent Directory: {selected_folder.get('details').get('name')} {selected_folder['id']}")
                    break
                else:
                    print("Invalid input. Please enter a valid number.")
                    continue
            except (ValueError, KeyError):
                print("Invalid input. Please enter a valid number.")

    except Exception as e:
        print(
            "Unexpected output from ICA. Could not fetch projects. "
            "Check that the ICA CLI is installed and working in the container "
            f"(try: icav2 --help). Error: {e}"
        )
        sys.exit(1)
    
    # Save if update = true
    if update_defaults:
        save_config(cfg, "config_bssh_to_ica.yaml")

    return cfg

def find_latest_bssh_data(project_cfg = "config_bssh_to_ica.yaml"):
    """
    Find the latest Basespace sequencing data ID in the default Basespace project and check 
    if it has already been linked to ICA. *WGS ONLY*

    """

    import json, sys
    from utils.utils import load_config
    from utils.ica import ica, ica_norm

    # Project defaults
    try:
        cfg = load_config(project_cfg)
        bssh_project_id = cfg["config_bssh_to_ica"].get("bssh_project_id")
        bssh_parent_dir_name = ica_norm(cfg["config_bssh_to_ica"].get("bssh_parent_dir_name"))
    except:
        print("find_latest_bssh_data() could not load project defaults.")
        sys.exit(1)
    
    try:
        # Get the latest data in the Basespace project and parent dir
        sortby = "timeModified Desc"
        data_out = ica([
            "projectdata", "list",
            "--max-items", "50",
            "--data-type", "FOLDER",
            "--output-format", "json",
            "--project-id", bssh_project_id, 
            "--parent-folder", bssh_parent_dir_name,
            "--sort-by", sortby,  
            "--file-name", "WGS_", 
            "--match-mode", "FUZZY",
        ])
        
        alldata = json.loads(data_out).get("items", [])
        if not alldata:
            print("No ICA data found for this account. Exiting.")
            sys.exit(1)

        # Exclude run names starting with "ws_WGS"
        data = [
            it for it in alldata
            if not (it.get("details", {}).get("name", "").startswith("ws_WGS"))
        ]
        
        if not data:
            print('No matching WGS runs after excluding "ws_WGS*". Exiting.')
            sys.exit(0)

        # Data table
        print("\nLatest Data: Name\tID\tTime Created")
        for i, dat in enumerate(data[:15]):
            name = dat['details'].get("name")
            dat_id = dat.get("id")
            timeCreated = dat['details'].get("timeCreated")
            print(f"  {i+1}. {name}\t{dat_id}\t{timeCreated}")

        # Select the latest data
        while True:
            try:

                visible = data[:15]
                
                # TAKE MOST RECENT WGS RUN #
                orchestration_cfg = load_config("orchestration.yaml")
                MOSTRECENTRUN = orchestration_cfg["orchestration"].get("most_recent_run")
                if MOSTRECENTRUN == True:
                    choice = 1
                else:
                    # OR CHOOSE A RUN
                    choice = input(f"\nSelect directory of FQ + associated QC files (1-{len(visible)}): ").strip()
                
                idx = int(choice) - 1
                if 0 <= idx < len(visible):
                    selected_data = visible[idx]
                    fq_inproject = selected_data["details"]["owningProjectName"]
                    fq_runid = selected_data["id"]
                    fq_dirname = selected_data["details"]["name"]
                    fq_dirpath = selected_data["details"]["path"]
                    fq_timecreated = selected_data["details"]["timeCreated"]
                    print(f"""Selected Data:
    Project:\t{fq_inproject}
    Directory:\t{fq_dirname}
    Created:\t{fq_timecreated}
    ID:\t{fq_runid}
    Path:\t{fq_dirpath}
    """)
                    break
                else:
                    print("Invalid input. Please enter a valid number.")
                    continue
            except (ValueError, KeyError):
                print("Invalid input. Please enter a valid number.")

        return fq_inproject, fq_runid, fq_dirname, fq_dirpath, fq_timecreated

    except Exception as e:
        print(
            "Unexpected output from ICA. Could not fetch latest Basespace sequencing data in the project. "
            "Check that the ICA CLI is installed and working in the container. Are you connected to the internet?"
            f"(try: icav2 --help). Error: {e}"
        )
        sys.exit(1)



def project_project_link(project_cfg = "config_bssh_to_ica.yaml", fq_runid = None, fq_dirpath = None):
    """
    Link new Basespace sequencing data to default ICA project. ICA CLI usage:
    """
    import json, sys
    from utils.utils import load_config
    from utils.ica import ica

    # Load project defaults
    try:
        cfg = load_config(project_cfg)
        bssh_project_id = cfg["config_bssh_to_ica"].get("bssh_project_id")
        ica_project_id = cfg["config_bssh_to_ica"].get("project_id")
    except:
        print("Could not load project defaults, config_bssh_to_ica.yaml.")
        sys.exit(1)
    
    # Check for pre-existing link
    try:
        data_out = ica([
            "projectdata", "list",
            "--parent-folder", fq_dirpath,
            "--project-id", ica_project_id,
            "--data-type", "FOLDER",
            "--output-format", "json",    
        ])
        data = json.loads(data_out).get("items", [])
        if data:
            print(f"Data from Basespace project already linked to ICA project {ica_project_id}. You may proceed, but should check that these data are what you want to submit.")
            return True

    except:
        print("ICA CLI error while attempting to confirm whether pre-existing link from Basespace project to ICA project exists. It's ok that a link isn't there, but the CLI should still work to confirm or deny this. Exiting.")
        sys.exit(1)
    
    # Link
    try:
        ica([
            "projectdata", "link", fq_runid,
            "--source-project-id", bssh_project_id,
            "--project-id", ica_project_id       
        ])
    except:
        print("Could not link data from Basespace project to ICA project.")
        sys.exit(1)
    
    # Confirm link
    try:
        data_out = ica([
            "projectdata", "list",
            "--parent-folder", fq_dirpath,
            "--project-id", ica_project_id,
            "--data-type", "FOLDER",
            "--output-format", "json",    
        ])
        data = json.loads(data_out).get("items", [])
        if not data:
            print("The linked directory is empty. Exiting.")
            sys.exit(1)
    except:
        print("Could not confirm link from Basespace project to ICA project.")
        sys.exit(1)
    
    return True





   