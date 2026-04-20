## Steps followed

1.  Create container registry
     - prereq: resource-group exists 
      ```
      az acr create --resource-group wf24 --name wfacr --sku Basic
      ```
2. Push image to registry
      - Run this from project root folder
      - Re-run if image changes (e.g. code changes)
      ```
      az acr build --registry wfacr --image logporter:latest .
      ```
   
3. Create the AKS cluster
      ```
      az aks create --resource-group wf24 --name wfakscluster --node-count 2 --generate-ssh-keys --attach-acr wfact
      ```
   
4. Get credentials 
      - this somehow gets `kubectl` to work against the AKS above
      ```
      az aks get-credentials --resource-group wf24 --name wfakscluster   
      ```
   
5. Modify config to use ACR 
      ```
      az acr list --resource-group wf24 --query "[].{acrLoginServer:loginServer}" --output table
      ```
      - Use this value in `container.name` in `aks-logporter.yaml`

6. Deploy the app
      - Modify in place
      ```
      kubectl apply -f aks-logporter.yml   
      ```
      - Replace with new
      ```
      kubectl replace -f aks-logporter.yml
      ```
   

### Notes/Troubleshooting
- `kubectl get pods -o wide` - view current pods
- `kubectl logs <pod>` - get logs from a pod
- If any aspect of the PV changes, need to delete the old one (they're immutable)
    - ```
      kubectl delete pv logporter-pv
      kubectl delete pvc lp-pv-claim
      ``` 
- To stop/pause the CronJob (or to restart it)

      
      kubectl patch cronjobs logporter-cron -p '{"spec": {"suspend": true}} 

